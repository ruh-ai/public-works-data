"""Normalized records that every connector produces."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime


@dataclass
class DocRef:
    url: str
    filename: str | None = None
    kind: str = "document"          # plans/specs/addendum/bid_form/results/qa/document
    addendum_no: int | None = None
    size_bytes: int | None = None
    posted_at: datetime | None = None
    requires_login: bool = False


@dataclass
class Party:
    company_name: str
    role: str                       # plan_holder/bidder/awardee/sub
    contact_name: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    zip: str | None = None
    bid_amount: float | None = None
    rank: int | None = None
    license_no: str | None = None


@dataclass
class Listing:
    external_id: str
    title: str
    url: str | None = None
    agency_name: str | None = None
    solicitation_no: str | None = None
    description: str | None = None
    status: str | None = None       # open/closed/awarded/cancelled/unknown
    bid_due_at: datetime | None = None
    posted_at: datetime | None = None
    prebid_at: datetime | None = None
    state: str | None = None
    county: str | None = None
    city: str | None = None
    est_value: float | None = None
    category: str | None = None
    is_construction: bool | None = None
    is_public: bool = True
    contact: dict | None = None
    documents: list[DocRef] = field(default_factory=list)
    participants: list[Party] = field(default_factory=list)
    qa_count: int | None = None
    raw: dict = field(default_factory=dict)
    # set by connector when detail() has filled documents/participants
    detail_loaded: bool = False

    def data(self) -> dict:
        """JSON-safe normalized fields (excluding raw)."""
        d = asdict(self)
        d.pop("raw", None)
        d.pop("detail_loaded", None)
        return _jsonable(d)


def _jsonable(v):
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return v
