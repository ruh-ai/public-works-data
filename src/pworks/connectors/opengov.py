"""OpenGov Procurement (procurement.opengov.com). Public JSON API, no login. Tier B.

Directory: GET /government (all agencies). List: POST /government/<slug>/project/public.
Detail: GET /project/<id> (summary, contacts, attachments, addenda, award). Plan holders: GET /project/<id>/planholders
(when the agency makes them public). We keep company + business contact fields only (never EIN/DUNS).
Attachment downloads go through short-lived signed links; the portal UI requires login to download, so documents are
recorded as metadata (requires_login) until Ruh decides how to fetch them.
"""
from __future__ import annotations

import html
import re

from ..model import DocRef, Listing, Party
from ..normalize import classify, parse_dt, parse_money
from .base import Connector, register

API = "https://api.procurement.opengov.com/api/v1"
PORTAL = "https://procurement.opengov.com/portal"
STATUSES = ["open", "pending", "evaluation", "awardPending"]


def _strip(s) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


@register
class OpenGov(Connector):
    platform = "opengov"

    def list(self, http):
        slug = self.config["slug"]
        page = 1
        while True:
            r = http.post(f"{API}/government/{slug}/project/public",
                          json={"filters": [{"type": "status", "value": STATUSES}], "page": page, "limit": 200})
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}: {r.text[:200]}")
            data = r.json()
            rows = data.get("rows") or []
            for p in rows:
                if p.get("isPrivate") or p.get("status") == "draft":
                    continue
                org = ((p.get("government") or {}).get("organization") or {})
                status = {"open": "open", "pending": "open", "evaluation": "closed", "awardPending": "closed"}.get(p.get("status"), "unknown")
                tmpl = (p.get("template") or {}).get("title")
                dept = (p.get("department") or {}).get("name")
                yield Listing(
                    external_id=str(p["id"]), title=(p.get("title") or "").strip() or str(p["id"]),
                    url=f"{PORTAL}/{slug}/projects/{p['id']}",
                    agency_name=org.get("name") or self.config.get("agency") or self.source["name"],
                    solicitation_no=p.get("financialId"), description=_strip(p.get("summary"))[:4000] or None,
                    status=status, bid_due_at=parse_dt(p.get("proposalDeadline")), posted_at=parse_dt(p.get("releaseProjectDate")),
                    state=org.get("state") or self.source.get("state"), city=org.get("city"),
                    category=" / ".join(x for x in (tmpl, dept) if x) or None,
                    raw={"opengov_status": p.get("status"), "template": tmpl, "department": dept,
                         "addenda": len(p.get("addendums") or [])},
                )
            if len(rows) < 200 or page * 200 >= int(data.get("count") or 0):
                return
            page += 1

    def detail(self, http, lst):
        is_c, _ = classify(lst.title, lst.description, lst.category)
        if is_c is False:
            return lst  # skip detail for clearly non-construction solicitations (consultant rosters, supplies)
        d = http.get(f"{API}/project/{lst.external_id}").json()
        lst.description = _strip(d.get("summary"))[:6000] or lst.description
        lst.prebid_at = parse_dt(d.get("preProposalDate"))
        lst.contact = {k: d.get(f"contact{v}") for k, v in (("name", "FullName"), ("email", "Email"),
                                                            ("phone", "PhoneComplete"), ("title", "Title"))}
        docs = []
        for a in d.get("attachments") or []:
            docs.append(DocRef(url=f"{API}/attachments/{a['id']}", filename=a.get("title") or a.get("filename"),
                               kind=_kind(a.get("title") or a.get("filename") or ""), requires_login=True))
        for ad in d.get("addendums") or []:
            if ad.get("status") != "released":
                continue
            for a in ad.get("attachments") or []:
                docs.append(DocRef(url=f"{API}/attachments/{a['id']}", filename=a.get("title") or a.get("filename"),
                                   kind="addendum" if not ad.get("isNotice") else "document",
                                   addendum_no=ad.get("number"), posted_at=parse_dt(ad.get("releasedAt")),
                                   requires_login=True))
        parties: list[Party] = []
        ev = d.get("evaluation") or {}
        if ev.get("isPublic"):
            amount = None
            m = re.findall(r"\$[\d,]+(?:\.\d+)?", ev.get("awardNote") or "")
            if m:
                amount = parse_money(m[-1])
            for sp in ev.get("selectedProposals") or []:
                if sp.get("companyName"):
                    parties.append(Party(company_name=sp["companyName"], role="awardee", bid_amount=amount))
            if parties:
                lst.status = "awarded"
        if d.get("showPlanholders"):
            try:
                for ph in http.get(f"{API}/project/{lst.external_id}/planholders").json() or []:
                    org = ph.get("organization") or {}
                    name = org.get("name") or ph.get("companyName")
                    if not name:
                        continue
                    parties.append(Party(
                        company_name=name, role="plan_holder", contact_name=ph.get("fullName") or ph.get("name"),
                        email=ph.get("email"), phone=org.get("phone") or ph.get("phone"),
                        address=org.get("address1"), city=org.get("city") or ph.get("city"),
                        state=org.get("state") or ph.get("state"), zip=org.get("zipCode")))
            except Exception:  # noqa: BLE001
                pass
        lst.qa_count = None
        lst.documents, lst.participants, lst.detail_loaded = docs, parties, True
        return lst


def _kind(name: str) -> str:
    n = name.lower()
    for k, kind in (("addend", "addendum"), ("plan", "plans"), ("drawing", "plans"), ("spec", "specs"),
                    ("bid form", "bid_form"), ("proposal form", "bid_form"), ("tab", "results")):
        if k in n:
            return kind
    return "document"
