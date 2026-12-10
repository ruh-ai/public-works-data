"""State contractor license data (free bulk sources) + matching companies to licenses.

WA: L&I contractor licenses, data.wa.gov m8qx-ubtq (Socrata, no key, updated ~3x/day)
OR: CCB active licenses, data.oregon.gov g77e-6bhs (one row per endorsement -> grouped by license)
CA: CSLB License Master. CSLB's firewall rejects scripted downloads, so download the CSV by hand from
    https://www.cslb.ca.gov/OnlineServices/DataPortal/ContractorList and put it at var/licenses/ca_cslb_master.csv
"""
from __future__ import annotations

import csv
import logging
from pathlib import Path

import httpx

from . import config, db
from .db import J
from .normalize import norm_company, norm_phone, parse_dt

log = logging.getLogger("pworks.licenses")
PAGE = 50000


def socrata_rows(domain: str, dataset: str):
    with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=180) as c:
        offset = 0
        while True:
            for attempt in range(4):
                try:
                    r = c.get(f"https://{domain}/resource/{dataset}.json",
                              params={"$limit": PAGE, "$offset": offset, "$order": ":id"})
                    r.raise_for_status()
                    break
                except httpx.HTTPError as e:
                    log.warning("socrata retry %s: %s", attempt, e)
            else:
                raise RuntimeError(f"failed to page {dataset} at offset {offset}")
            rows = r.json()
            yield from rows
            if len(rows) < PAGE:
                return
            offset += PAGE


def _d(v):
    dt = parse_dt(v)
    return dt.date() if dt else None


def wa_records():
    for r in socrata_rows("data.wa.gov", "m8qx-ubtq"):
        if not r.get("businessname") or not r.get("contractorlicensenumber"):
            continue
        yield {
            "state": "WA", "board": "WA L&I", "license_no": r["contractorlicensenumber"], "business_name": r["businessname"],
            "classifications": [x for x in (r.get("contractorlicensetypecodedesc"), r.get("specialtycode1desc")) if x],
            "status": (r.get("contractorlicensestatus") or "").lower() or None,
            "issued_on": _d(r.get("licenseeffectivedate")), "expires_on": _d(r.get("licenseexpirationdate")),
            "address": r.get("address1"), "city": r.get("city"), "zip": r.get("zip"), "phone": norm_phone(r.get("phonenumber")),
            "business_type": r.get("businesstypecodedesc"),
            "data": {"ubi": r.get("ubi"), "principal": r.get("primaryprincipalname"), "addr_state": r.get("state")},
        }


def or_records():
    by_lic: dict[str, dict] = {}
    for r in socrata_rows("data.oregon.gov", "g77e-6bhs"):
        no = r.get("license_number")
        if not no or not r.get("full_name"):
            continue
        rec = by_lic.get(no)
        if rec is None:
            rec = by_lic[no] = {
                "state": "OR", "board": "OR CCB", "license_no": no, "business_name": r["full_name"], "classifications": [],
                "status": "active", "issued_on": _d(r.get("orig_regis_date")), "expires_on": _d(r.get("lic_exp_date")),
                "address": r.get("address"), "city": r.get("city"), "zip": r.get("zip_code"),
                "phone": norm_phone(r.get("phone_number")), "business_type": None,
                "data": {"rmi": r.get("rmi_name"), "county": r.get("county_name"), "bond_company": r.get("bond_company"),
                         "bond_amount": r.get("bond_amount"), "ins_company": r.get("ins_company"),
                         "ins_amount": r.get("ins_amount"), "addr_state": r.get("state")},
            }
        e = r.get("endorsement_text")
        if e and e not in rec["classifications"]:
            rec["classifications"].append(e)
    yield from by_lic.values()


CA_FILE = "licenses/ca_cslb_master.csv"


def ca_records():
    path = config.DATA_DIR / CA_FILE
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Download the License Master CSV by hand from "
            "https://www.cslb.ca.gov/OnlineServices/DataPortal/ContractorList (CSLB blocks scripted downloads).")
    with path.open(newline="", encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.DictReader(fh):
            g = {k.strip().lower().replace(" ", ""): (v or "").strip() for k, v in r.items() if k}
            no = g.get("licenseno") or g.get("licensenumber")
            name = g.get("businessname") or g.get("fullbusinessname")
            if not no or not name:
                continue
            classes = g.get("classifications(s)") or g.get("classifications") or g.get("classification") or ""
            yield {
                "state": "CA", "board": "CA CSLB", "license_no": no, "business_name": name,
                "classifications": [c.strip() for c in classes.replace("|", ",").split(",") if c.strip()],
                "status": (g.get("primarystatus") or g.get("status") or "").lower() or None,
                "issued_on": _d(g.get("issuedate")), "expires_on": _d(g.get("expirationdate")),
                "address": g.get("mailingaddress") or g.get("address"), "city": g.get("city"), "zip": g.get("zipcode"),
                "phone": norm_phone(g.get("businessphone") or g.get("phone")), "business_type": g.get("businesstype"),
                "data": {"county": g.get("county")},
            }


LOADERS = {"WA": wa_records, "OR": or_records, "CA": ca_records}


def load(state: str) -> dict:
    n = 0
    with db.connect() as conn:
        batch = []
        for rec in LOADERS[state]():
            batch.append(rec)
            if len(batch) >= 2000:
                n += _upsert(conn, batch); batch = []
        if batch:
            n += _upsert(conn, batch)
    return {"loaded": n}


def _upsert(conn, recs: list[dict]) -> int:
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO license (state, board, license_no, business_name, norm_name, classifications, status, issued_on,
                   expires_on, address, city, zip, phone, business_type, data)
               VALUES (%(state)s,%(board)s,%(license_no)s,%(business_name)s,%(norm_name)s,%(classifications)s,%(status)s,
                   %(issued_on)s,%(expires_on)s,%(address)s,%(city)s,%(zip)s,%(phone)s,%(business_type)s,%(data)s)
               ON CONFLICT (state, board, license_no) DO UPDATE SET business_name=EXCLUDED.business_name,
                   norm_name=EXCLUDED.norm_name, classifications=EXCLUDED.classifications, status=EXCLUDED.status,
                   issued_on=EXCLUDED.issued_on, expires_on=EXCLUDED.expires_on, address=EXCLUDED.address,
                   city=EXCLUDED.city, zip=EXCLUDED.zip, phone=EXCLUDED.phone, business_type=EXCLUDED.business_type,
                   data=EXCLUDED.data, updated_at=now()""",
            [{**r, "norm_name": norm_company(r["business_name"]), "data": J(r["data"])} for r in recs],
        )
    conn.commit()
    return len(recs)


def match_companies() -> dict:
    """Link companies to licenses: exact normalized name + state, then phone, then close fuzzy name. Fill gaps."""
    with db.connect() as conn:
        a = conn.execute(
            """UPDATE license l SET company_id = c.id FROM company c
               WHERE l.company_id IS NULL AND l.norm_name = c.norm_name AND l.norm_name <> ''
                 AND (c.state IS NULL OR c.state = l.state)""").rowcount
        b = conn.execute(
            """UPDATE license l SET company_id = c.id FROM company c
               WHERE l.company_id IS NULL AND c.phone IS NOT NULL AND l.phone = c.phone
                 AND similarity(l.norm_name, c.norm_name) >= 0.4""").rowcount
        c_ = conn.execute(
            """UPDATE license l SET company_id = m.cid FROM (
                 SELECT DISTINCT ON (c.id) c.id AS cid, l2.id AS lid FROM company c
                 JOIN license l2 ON l2.norm_name % c.norm_name AND (c.state IS NULL OR c.state = l2.state)
                 WHERE NOT EXISTS (SELECT 1 FROM license x WHERE x.company_id = c.id)
                   AND similarity(l2.norm_name, c.norm_name) >= 0.85
                 ORDER BY c.id, similarity(l2.norm_name, c.norm_name) DESC) m
               WHERE l.id = m.lid AND l.company_id IS NULL""").rowcount
        # fill company contact gaps from the license record
        conn.execute(
            """UPDATE company c SET phone = coalesce(c.phone, l.phone), address = coalesce(c.address, l.address),
                   city = coalesce(c.city, l.city), zip = coalesce(c.zip, l.zip), state = coalesce(c.state, l.state)
               FROM license l WHERE l.company_id = c.id""")
    return {"by_name": a, "by_phone": b, "by_fuzzy": c_}
