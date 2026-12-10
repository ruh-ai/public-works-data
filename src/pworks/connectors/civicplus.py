"""CivicPlus "Bid Postings" module (/Bids.aspx). Used by thousands of small city/county/district websites.

Listing: one page per site (`/Bids.aspx?showAllBids=on` includes closed/awarded). Detail: `/bids.aspx?bidID=<n>`
with a label/value layout. Documents are public links to /DocumentCenter/View/<id>. Tier B.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..model import DocRef, Listing
from ..normalize import parse_dt
from .base import Connector, register

SIGNATURES = ("bids.aspx?bidID=", "bidsHeader", "frmCategories", "BidListHeader")


def looks_like_civicplus_bids(html: str) -> bool:
    return any(s.lower() in html.lower() for s in SIGNATURES)


def _txt(node) -> str:
    return re.sub(r"\s+", " ", node.text(separator=" ")).strip() if node else ""


@register
class CivicPlus(Connector):
    platform = "civicplus"

    def list(self, http):
        base = self.source["url"]
        url = base + ("&" if "?" in base else "?") + "showAllBids=on"
        r = http.get(url)
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        tree = HTMLParser(r.text)
        cutoff = datetime.now(timezone.utc) - timedelta(days=int(self.config.get("history_days", 120)))
        for row in tree.css("div.listItemsRow"):
            a = row.css_first(".bidTitle a")
            if not a:
                continue
            href = a.attributes.get("href") or ""
            m = re.search(r"bidID=(\d+)", href, re.I)
            if not m:
                continue
            title_block = _txt(row.css_first(".bidTitle"))
            bid_no = None
            mm = re.search(r"Bid No\.?\s*(.+?)(?:$|\s{2,})", title_block)
            if mm:
                bid_no = mm.group(1).strip()
            spans = [_txt(s) for s in row.css(".bidStatus div:nth-child(2) span")]
            status = spans[0].lower() if spans else None
            closes = spans[1] if len(spans) > 1 else None
            due = parse_dt(closes)
            if due and due < cutoff and _status(status) != "open":
                continue  # old history: skip (results for recent bids are kept)
            yield Listing(
                external_id=m.group(1), title=_txt(a), url=urljoin(r.url, href),
                agency_name=self.config.get("agency") or self.source["name"], solicitation_no=bid_no,
                status=_status(status), bid_due_at=due, state=self.source.get("state"),
                city=self.config.get("city"), raw={"status_text": status, "closes": closes},
            )

    def detail(self, http, lst):
        r = http.get(lst.url)
        tree = HTMLParser(r.text)
        fields: dict[str, str] = {}
        for tr in tree.css("table[summary='Bid details'] tr"):
            tds = tr.css("td")
            if len(tds) >= 2:
                fields[_txt(tds[0]).rstrip(":").lower()] = _txt(tds[1])
        # label/value pairs: <span class=BidListHeader>Label:</span> followed by <span class=BidDetail>value</span>
        rows = tree.css("table[summary='Bid Details'] tr")
        for i, tr in enumerate(rows):
            h = tr.css_first(".BidListHeader")
            if h and i + 1 < len(rows):
                fields[_txt(h).rstrip(":").lower()] = _txt(rows[i + 1])
        docs = []
        for a in tree.css(".relatedDocuments a"):
            href = a.attributes.get("href")
            if href:
                name = _txt(a)
                docs.append(DocRef(url=urljoin(r.url, href), filename=name, kind=_doc_kind(name)))
        desc_parts = [fields.get(k) for k in ("description", "scope of work", "bid description") if fields.get(k)]
        lst.description = "\n".join(desc_parts) or lst.description
        lst.solicitation_no = fields.get("bid number") or lst.solicitation_no
        lst.category = fields.get("category")
        lst.posted_at = parse_dt(fields.get("publication date/time")) or lst.posted_at
        lst.bid_due_at = parse_dt(fields.get("closing date/time")) or lst.bid_due_at
        for k, v in fields.items():
            if "pre-bid" in k or "prebid" in k or "pre bid" in k:
                lst.prebid_at = parse_dt(v)
            if "contact" in k and v:
                lst.contact = {"text": v[:300]}
        lst.status = _status(fields.get("status")) or lst.status
        lst.documents = docs
        lst.raw = {**lst.raw, "fields": fields}
        lst.detail_loaded = True
        return lst


def _status(s: str | None) -> str | None:
    s = (s or "").lower()
    if not s:
        return None
    if "award" in s:
        return "awarded"
    if "cancel" in s:
        return "cancelled"
    if "open" in s:
        return "open"
    if "close" in s:
        return "closed"
    return "unknown"


def _doc_kind(name: str) -> str:
    n = name.lower()
    if "addend" in n:
        return "addendum"
    if "plan" in n or "drawing" in n:
        return "plans"
    if "spec" in n or "manual" in n or "provision" in n:
        return "specs"
    if "tab" in n or "result" in n:
        return "results"
    if "proposal" in n or "bid form" in n:
        return "bid_form"
    return "document"
