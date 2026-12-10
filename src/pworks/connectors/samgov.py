"""SAM.gov Contract Opportunities API (US federal, incl. USACE). Tier A: free API key required.

Docs: https://open.gsa.gov/api/get-opportunities-public-api/
Set SAM_API_KEY. One source row per state; filters to construction (NAICS 23*, PSC Y/Z).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .. import config
from ..model import DocRef, Listing
from ..normalize import parse_dt
from .base import Connector, register

API = "https://api.sam.gov/opportunities/v2/search"
CONSTRUCTION_NAICS = ("23",)


@register
class SamGov(Connector):
    platform = "samgov"

    def list(self, http):
        if not config.SAM_API_KEY:
            raise RuntimeError("SAM_API_KEY not set (free key from sam.gov account settings)")
        state = self.source.get("state")
        days = int(self.config.get("days_back", 60))
        posted_to = datetime.now()
        posted_from = posted_to - timedelta(days=days)
        offset, limit = 0, 1000
        while True:
            params = {
                "api_key": config.SAM_API_KEY, "limit": limit, "offset": offset, "state": state,
                "postedFrom": posted_from.strftime("%m/%d/%Y"), "postedTo": posted_to.strftime("%m/%d/%Y"),
            }
            data = http.get(API, params=params).json()
            items = data.get("opportunitiesData") or []
            for o in items:
                naics = str(o.get("naicsCode") or "")
                psc = str(o.get("classificationCode") or "")
                if not (naics.startswith(CONSTRUCTION_NAICS) or psc[:1] in ("Y", "Z")):
                    continue
                yield self._to_listing(o, state)
            offset += limit
            if offset >= int(data.get("totalRecords") or 0) or not items:
                break

    def _to_listing(self, o: dict, state: str | None) -> Listing:
        pop = o.get("placeOfPerformance") or {}
        status = "open" if o.get("active") == "Yes" else "closed"
        if (o.get("type") or "").lower().startswith("award"):
            status = "awarded"
        poc = (o.get("pointOfContact") or [{}])[0] if o.get("pointOfContact") else None
        docs = [DocRef(url=u, filename=u.rsplit("/", 1)[-1]) for u in (o.get("resourceLinks") or [])]
        lst = Listing(
            external_id=o["noticeId"], title=o.get("title") or "(untitled)", url=o.get("uiLink"),
            agency_name=o.get("fullParentPathName") or o.get("department"), solicitation_no=o.get("solicitationNumber"),
            status=status, bid_due_at=parse_dt(o.get("responseDeadLine")), posted_at=parse_dt(o.get("postedDate")),
            state=(pop.get("state") or {}).get("code") or state, city=(pop.get("city") or {}).get("name"),
            category=f"NAICS {o.get('naicsCode')} / PSC {o.get('classificationCode')} / {o.get('type')}",
            is_construction=True,
            contact={"name": poc.get("fullName"), "email": poc.get("email"), "phone": poc.get("phone")} if poc else None,
            documents=docs, raw=o, detail_loaded=True,
        )
        award = o.get("award") or {}
        if award.get("awardee", {}).get("name"):
            from ..model import Party
            a = award["awardee"]
            loc = a.get("location") or {}
            lst.participants.append(Party(company_name=a["name"], role="awardee", bid_amount=_f(award.get("amount")),
                                          city=(loc.get("city") or {}).get("name"), state=(loc.get("state") or {}).get("code")))
        return lst


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
