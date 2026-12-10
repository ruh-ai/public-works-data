"""State DOT connectors: Caltrans, WSDOT, ODOT. All tier A/B (public, no login). See docs/research/02-dots.md."""
from __future__ import annotations

import html as htmlmod
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..model import DocRef, Listing, Party
from ..normalize import parse_dt, parse_money
from .base import Connector, register


def _clean(s) -> str:
    return re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", s or ""))).replace("​", "").strip()


def _kind(name: str, folder: str = "") -> str:
    n = f"{folder} {name}".lower()
    if "addend" in n:
        return "addendum"
    if "q&a" in n or "question" in n:
        return "qa"
    if "plan" in n and "holder" not in n:
        return "plans"
    if "spec" in n:
        return "specs"
    if "tab" in n or "result" in n or "_bt" in n:
        return "results"
    if "form" in n or "proposal" in n:
        return "bid_form"
    return "document"


# ============================================================================================ Caltrans
CT = "https://ppmoe.dot.ca.gov"
CT_PORTAL = "2086b814c3221200f3897bfaa2d3aea8"


def ct_page(http, page_id, **params) -> dict:
    r = http.get(f"{CT}/api/now/sp/page", params={"id": page_id, "portal_id": CT_PORTAL, **params},
                 headers={"Accept": "application/json"})
    out: dict = {}

    def walk(o):
        if isinstance(o, dict):
            w = o.get("widget")
            if isinstance(w, dict) and w.get("id") and "data" in w:
                out[w["id"]] = w["data"]
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(r.json()["result"])
    return out


def ct_flat(item: dict) -> dict:
    d = {"id": (item.get("display_field") or {}).get("display_value"), "sys_id": item.get("sys_id")}
    for f in item.get("secondary_fields", []):
        if f.get("label"):
            d[f["label"]] = f.get("display_value")
    for k, v in item.items():
        if k not in ("secondary_fields", "display_field"):
            d.setdefault(k, v)
    return d


@register
class Caltrans(Connector):
    platform = "caltrans"

    def list(self, http):
        items: dict[str, Listing] = {}
        for a in map(ct_flat, ct_page(http, "cc_advertisement", timespan="all")["cc_advertisements"]["list"]):
            ea = a["id"]
            loc = a.get("Location Description") or ""
            items[ea] = Listing(
                external_id=ea, title=_clean(a.get("Work Description")) or ea,
                url=f"{CT}/cc?id=cc_advertisement_details&ad_id={ea}", agency_name="Caltrans",
                solicitation_no=ea, description=_clean(loc), status="open", bid_due_at=parse_dt(a.get("Bid Open Date")),
                posted_at=parse_dt(a.get("Advertisement Date")), state="CA", county=_clean(a.get("County-Route-PM")),
                est_value=parse_money(a.get("Call Out Number")), category="Highway construction", is_construction=True,
                qa_count=_int(a.get("inquiryCount")),
                raw={k: a.get(k) for k in ("License Callout", "licenses", "Type of Goal", "Total Working Days", "addendaCount")},
            )
        # recent awards (this month + previous): adds awardee + low bid
        today = date.today()
        prev = today.replace(day=1) - timedelta(days=1)
        for y, m in {(today.year, today.month), (prev.year, prev.month)}:
            data = ct_page(http, "cc_awarded", award_year=str(y), award_month=f"{m:02d}")
            for a in map(ct_flat, data.get("cc_awarded_contracts_results", {}).get("list", [])):
                ea = a["id"]
                lst = items.get(ea) or Listing(
                    external_id=ea, title=_clean(a.get("Work Description")) or ea,
                    url=f"{CT}/cc?id=cc_advertisement_details&ad_id={ea}", agency_name="Caltrans", solicitation_no=ea,
                    bid_due_at=parse_dt(a.get("Bid Open Date")), state="CA", county=_clean(a.get("County-Route-PM")),
                    category="Highway construction", is_construction=True)
                items[ea] = lst
                lst.status = "awarded"
                if a.get("Name"):
                    lst.raw["award"] = {"name": a.get("Name"), "low_bid": a.get("bidAmount"),
                                        "awarded": a.get("Awarded Amount"), "phone": a.get("phoneNumber"),
                                        "date": a.get("Award Date/Rejected Date")}
        yield from items.values()

    def detail(self, http, lst):
        det = ct_page(http, "cc_advertisement_details", ad_id=lst.external_id)
        parties = []
        for p in (det.get("cc_detail_plan_holders") or {}).get("list", []):
            if p.get("companyName"):
                parties.append(Party(company_name=p["companyName"], role="plan_holder", contact_name=p.get("contact"),
                                     phone=p.get("phone"), email=p.get("email"), address=p.get("address")))
        for s in (det.get("cc_detail_subs") or {}).get("list", []) or []:
            name = s.get("companyName") or s.get("company") or s.get("name")
            if name:
                parties.append(Party(company_name=name, role="sub", contact_name=s.get("contact"),
                                     phone=s.get("phone"), email=s.get("email")))
        aw = lst.raw.get("award")
        if aw:
            parties.append(Party(company_name=aw["name"], role="awardee", phone=aw.get("phone"),
                                 bid_amount=parse_money(aw.get("awarded") or aw.get("low_bid"))))
        docs = []
        bid_docs = det.get("cc_detail_bid_docs") or {}
        for level in bid_docs.get("allTags", []) or []:
            for tag in level:
                path = tag.get("filePath") or ""
                for rec in tag.get("records", []):
                    fn = (rec.get("display_field") or {}).get("display_value")
                    m = re.search(r"ad(\d+)", path)
                    docs.append(DocRef(
                        url=f"{CT}/api/x_cado2_contractor/public_attachment_downloader_api/{rec['sys_id']}", filename=fn,
                        kind=_kind(fn or "", path), addendum_no=int(m.group(1)) if "addend" in path and m else None,
                        requires_login=path.startswith("plans")))  # plans need login + NDA
        lst.participants, lst.documents, lst.detail_loaded = parties, docs, True
        return lst


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


# ============================================================================================ WSDOT
WS = "https://wsdot.wa.gov"
WS_LIST = WS + "/business-wsdot/contracts/search-contracting-opportunities"
WS_RESULTS = WS + "/business-wsdot/contracts/about-public-works-contracts/bid-opening-results"
FTP = "https://ftp.wsdot.wa.gov"


def wsdot_planholders(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"^\s*(\d{5,6})\s+PHONE:\s*(.*?)\s*\n\s*FAX:\s*(.*?)\s*\n\s*EMAIL:\s*(.*?)\s*\n\s*\*?(.+?)\s*\n",
                         text, re.M):
        out.append(dict(vendor_no=m.group(1), phone=m.group(2), email=m.group(4), company=m.group(5).strip()))
    return out


@register
class WSDOT(Connector):
    platform = "wsdot"

    def list(self, http):
        items: dict[str, Listing] = {}
        params = {"field_tags_target_id[107]": "107", "field_contract_status_target_id[123]": "123",
                  "field_contract_status_target_id[120]": "120", "sort_by": "field_submittal_due_date_and_tim_value"}
        for page in range(20):
            h = HTMLParser(http.get(WS_LIST, params={**params, "page": page}).text)
            rows = h.css(".view-content .views-row")
            for r in rows:
                a = r.css_first("h2 a")
                cn = r.css_first(".contract-number")
                if not a or not cn:
                    continue
                cid = cn.text(strip=True).split(":")[-1].strip()
                due = r.css_first(".submittal-date time")
                pub = r.css_first(".publication-date time")
                tags = [li.text(strip=True) for li in r.css(".news-tags li")]
                status = "open" if "Advertised" in tags else ("closed" if "Pending Award" in tags else None)
                items[cid] = Listing(
                    external_id=cid, title=a.text(strip=True), url=urljoin(WS, a.attributes.get("href")),
                    agency_name="Washington State Department of Transportation", solicitation_no=cid, status=status,
                    bid_due_at=parse_dt(due.attributes.get("datetime") if due else None),
                    posted_at=parse_dt(pub.attributes.get("datetime") if pub else None), state="WA",
                    county=", ".join(t for t in tags if "County" in t) or None,
                    description=(r.css_first(".overview").text(strip=True) if r.css_first(".overview") else None),
                    category="Highway construction", is_construction=True)
            if not rows or not (h.css_first(".pager__item--next a") or h.css_first("li.pager-next a")):
                break
        # bid opening results (apparent low/second/third + engineer's estimate)
        try:
            self._results(http, items)
        except Exception as e:  # noqa: BLE001
            self.results_error = str(e)
        yield from items.values()

    def _results(self, http, items):
        h = HTMLParser(http.get(WS_RESULTS).text)
        body = (h.css_first("article") or h.body).text(separator=" ", strip=True).replace("\xa0", " ")
        for blk in re.split(r"(?<!\d)(?=\d{1,2}/\d{1,2}/\d{4} bid opening)", body)[1:]:
            bid_date = parse_dt(blk.split(" ", 1)[0])
            for it in re.split(r"Item no\. \d+:", blk)[1:]:
                cn = re.search(r"Contract number:\s*(\S+)", it)
                if not cn:
                    continue
                cid = cn.group(1).strip(".,;")
                title = it.split("Contract number:")[0].strip()
                lst = items.get(cid) or Listing(
                    external_id=cid, title=title[:300], agency_name="Washington State Department of Transportation",
                    solicitation_no=cid, bid_due_at=bid_date, state="WA", category="Highway construction",
                    is_construction=True, url=WS_RESULTS)
                items[cid] = lst
                if lst.status in (None, "open") and bid_date and bid_date < datetime.now(timezone.utc):
                    lst.status = "closed"
                est = re.search(r"Engineer's estimate:\s*(\$[\d,\.]+)", it)
                if est:
                    lst.raw["engineers_estimate"] = parse_money(est.group(1))
                    lst.est_value = lst.est_value or parse_money(est.group(1))
                rank_no = {"low": 1, "second": 2, "third": 3}
                lst.raw["bidders"] = [
                    {"rank": rank_no[rk], "name": nm.strip(), "amount": parse_money(amt)}
                    for rk, nm, amt in re.findall(r"Apparent (low|second|third):\s*(.+?)\s+-\s+(\$[\d,\.]+)", it)]

    def detail(self, http, lst):
        parties = [Party(company_name=b["name"], role="bidder", bid_amount=b["amount"], rank=b["rank"])
                   for b in lst.raw.get("bidders", [])]
        docs: list[DocRef] = []
        if lst.url and lst.url.startswith(WS + "/business-wsdot/contracting-opportunities"):
            page = http.get(lst.url).text
            text = re.sub(r"(\s*\|\s*)+", " | ", re.sub(r"<[^>]+>", " | ", htmlmod.unescape(page)))
            m = re.search(r"Estimated value \|\s*([^|]+)", text)
            if m:
                lst.raw["estimated_range"] = m.group(1).strip()
                nums = [parse_money(x) for x in re.findall(r"\$[\d,]+", m.group(1))]
                if nums:
                    lst.est_value = max(nums)
            m = re.search(r"Contract summary \|\s*([^|]+)", text)
            if m:
                lst.description = m.group(1).strip()
            m = re.search(r"Contact \|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+@[^|]+)\|\s*([^|]+)\|", text)
            if m:
                lst.contact = {"name": m.group(1).strip(), "title": m.group(2).strip(), "email": m.group(3).strip(),
                               "phone": m.group(4).strip()}
            ftp = re.search(r'href="(https://ftp\.wsdot\.wa\.gov/contracts/[^"]+)"', page)
            if ftp:
                base = htmlmod.unescape(ftp.group(1)).rstrip("/") + "/"
                for folder, href, name in self._ls(http, base):
                    if href.endswith("/"):
                        for _, fhref, fname in self._ls(http, href):
                            if fhref.endswith("/"):
                                continue
                            if folder.lower() == "planholders" and fname.lower().endswith(".txt"):
                                for ph in wsdot_planholders(http.get(fhref).text):
                                    parties.append(Party(company_name=ph["company"], role="plan_holder",
                                                         phone=ph["phone"], email=ph["email"]))
                                continue
                            m2 = re.search(r"(\d+)", fname) if folder.lower() == "addenda" else None
                            docs.append(DocRef(url=fhref, filename=fname, kind=_kind(fname, folder),
                                               addendum_no=int(m2.group(1)) if m2 else None))
        lst.participants, lst.documents, lst.detail_loaded = parties, docs, True
        return lst

    def _ls(self, http, url):
        """Parse an IIS directory listing -> [(folder_name_of_url, absolute_href, link_text)]."""
        page = http.get(url).text
        folder = url.rstrip("/").rsplit("/", 1)[-1]
        folder = htmlmod.unescape(folder)
        out = []
        for href, text in re.findall(r'<A HREF="([^"]+)">([^<]+)</A>', page, re.I):
            if "Parent Directory" in text:
                continue
            out.append((htmlmod.unescape(text) if href.endswith("/") else folder, urljoin(FTP, htmlmod.unescape(href)),
                        htmlmod.unescape(text)))
        return out


# ============================================================================================ ODOT
OR = "https://www.oregon.gov"
OR_API = OR + "/odot/Business/Procurement/_api/web/GetList('{}')/items"


def odot_list(http, list_url, top=100):
    # NB: '$orderby=ID desc' gets a 503 from the oregon.gov WAF; 'Id desc' works.
    url = OR_API.format(quote(list_url, safe="")) + f"?$top={top}&$orderby=Id%20desc"
    return http.get(url, headers={"Accept": "application/json;odata=nometadata"}).json()["value"]


def _links(s):
    return [OR + h if h.startswith("/") else h for h in re.findall(r'href="([^"]+)"', s or "")]


@register
class ODOT(Connector):
    platform = "odot"

    def list(self, http):
        since = (date.today() - timedelta(days=int(self.config.get("history_days", 60)))).isoformat()
        for p in odot_list(http, "/odot/Business/Procurement/Lists/Project", 120):
            bid = (p.get("Call_x0020_Number") or "")[:10]  # sic: this column holds the bid opening date
            cn = p.get("Contract_x0020_Number")
            if not cn or not bid or bid < since:
                continue
            docs = []
            for field, kind in (("Bid_x0020_Tabulations", "results"), ("Awarded_x0020_Contracts", "results"),
                                ("Notice_x0020_of_x0020_Intent", "document"), ("SDF_x0020_Forms", "bid_form")):
                for u in _links(p.get(field)):
                    docs.append(DocRef(url=u, filename=u.rsplit("/", 1)[-1], kind=kind))
            due = parse_dt(bid)
            status = "open" if due and due.date() >= date.today() else "closed"
            if p.get("Awarded_x0020_Contracts"):
                status = "awarded"
            yield Listing(
                external_id=str(cn), title=_clean(p.get("Project_x0020_Name")) or str(cn),
                url=OR + "/odot/Business/Procurement/Pages/NTC.aspx", agency_name="Oregon Department of Transportation",
                solicitation_no=f"C{cn}" if not str(cn).startswith("C") else str(cn), status=status, bid_due_at=due,
                posted_at=parse_dt(p.get("Ad_x0020_Date")), state="OR", county=", ".join(p.get("County") or []) or None,
                category="Highway construction", is_construction=True, documents=docs, detail_loaded=True,
                raw={"call_order": p.get("Call_x0020_Number0")})
