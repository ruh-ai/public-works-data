"""Text normalization, date parsing and rule-based construction/trade classification (no paid AI)."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from dateutil import parser as dparser

PACIFIC = ZoneInfo("America/Los_Angeles")

_COMPANY_SUFFIX = re.compile(
    r"\b(incorporated|inc|llc|l\.l\.c|ltd|limited|corp|corporation|co|company|lp|llp|pllc|pc|dba|the)\b\.?"
)
_NON_ALNUM = re.compile(r"[^a-z0-9 ]+")
_WS = re.compile(r"\s+")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm_text(s: str | None) -> str:
    if not s:
        return ""
    s = strip_accents(s).lower().replace("&", " and ")
    s = _NON_ALNUM.sub(" ", s)
    return _WS.sub(" ", s).strip()


def norm_company(s: str | None) -> str:
    s = norm_text(s)
    s = _COMPANY_SUFFIX.sub(" ", s)
    return _WS.sub(" ", s).strip()


def norm_solicitation(s: str | None) -> str:
    if not s:
        return ""
    return re.sub(r"[^A-Z0-9]", "", strip_accents(s).upper())


def norm_phone(s: str | None) -> str | None:
    if not s:
        return None
    d = re.sub(r"\D", "", s)
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return d if len(d) == 10 else None


def parse_dt(s, tz=PACIFIC) -> datetime | None:
    """Parse a date/time string; naive values are assumed to be in the source's local time zone."""
    if s in (None, "", 0):
        return None
    if isinstance(s, datetime):
        dt = s
    elif isinstance(s, (int, float)):
        dt = datetime.fromtimestamp(s / 1000 if s > 1e11 else s, tz)
    else:
        try:
            dt = dparser.parse(str(s), fuzzy=True)
        except (ValueError, OverflowError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt


def parse_money(s) -> float | None:
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    m = re.search(r"-?\$?\s*([\d,]+(?:\.\d+)?)\s*(k|m|million|thousand)?", str(s), re.I)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    if unit in ("k", "thousand"):
        v *= 1_000
    elif unit in ("m", "million"):
        v *= 1_000_000
    return v


# --- Construction & trade classification -------------------------------------------------------
# Keyword rules mapped to trades (roughly CSI MasterFormat divisions). Cheap, transparent, tunable.
TRADES: dict[str, list[str]] = {
    "sitework": ["grading", "excavation", "earthwork", "site work", "sitework", "demolition", "clearing", "erosion control"],
    "paving": ["paving", "asphalt", "overlay", "pavement", "slurry seal", "chip seal", "resurfacing", "striping", "crack seal"],
    "concrete": ["concrete", "sidewalk", "curb", "gutter", "ada ramp", "curb ramp", "flatwork"],
    "utilities": ["water main", "sewer", "storm drain", "stormwater", "pipeline", "waterline", "water line", "lift station",
                  "pump station", "culvert", "manhole", "force main", "utility"],
    "bridges": ["bridge", "overpass", "seismic retrofit"],
    "roads": ["roadway", "street improvement", "road improvement", "highway", "intersection", "roundabout", "guardrail"],
    "electrical": ["electrical", "lighting", "signal", "traffic signal", "solar", "ev charging", "generator", "fiber"],
    "mechanical": ["hvac", "mechanical", "boiler", "chiller", "plumbing", "fire sprinkler", "fire suppression"],
    "roofing": ["roof", "roofing", "reroof"],
    "building": ["building", "renovation", "remodel", "tenant improvement", "addition", "modernization", "facility",
                 "construction of", "new construction", "restroom", "fire station", "library", "school"],
    "landscaping": ["landscape", "landscaping", "irrigation", "park improvement", "playground", "tree"],
    "painting": ["painting", "coating", "graffiti"],
    "water_treatment": ["treatment plant", "wastewater", "wwtp", "reservoir", "water tank", "well"],
    "environmental": ["abatement", "asbestos", "remediation", "hazardous"],
    "marine": ["dock", "pier", "marina", "dredg", "seawall", "boat launch"],
    "fencing": ["fence", "fencing"],
}
CONSTRUCTION_HINTS = [
    "construction", "construct", "improvement", "improvements", "rehabilitation", "rehab", "replacement", "repair",
    "install", "installation", "retrofit", "upgrade", "project", "public works", "capital improvement", "cip",
]
NON_CONSTRUCTION = [
    "software", "consulting services", "audit", "insurance", "janitorial", "uniform", "vehicle purchase", "food service",
    "printing services", "legal services", "staffing", "banking", "copier", "it services", "medical", "towing",
    "professional services", "design services", "engineering services", "architectural services", "on-call",
    "request for qualifications", "rfq for", "statement of qualifications", "supplies", "equipment purchase",
    "event", "events", "program management", "grant", "study", "master plan", "assessment", "survey services",
    "management services", "marketing", "advertising", "catering", "security services", "landscape maintenance",
    "maintenance services", "lease", "sale of", "disposal", "collection services", "consultant", "consultants",
    "roster", "cleaning services", "laundry", "fuel", "vehicles", "software", "subscription", "licenses",
]


def classify(title: str | None, description: str | None = None, category: str | None = None) -> tuple[bool | None, list[str]]:
    text = " " + norm_text(" ".join(x for x in (title, category, (description or "")[:2000]) if x)) + " "
    trades = sorted({t for t, kws in TRADES.items() if any(f" {norm_text(k)}" in text for k in kws)})
    cat = norm_text(category)
    if any(k in cat for k in ("construction", "public works")):
        return True, trades
    non = any(f" {norm_text(k)} " in text for k in NON_CONSTRUCTION)
    hint = any(f" {norm_text(k)} " in text for k in CONSTRUCTION_HINTS)
    if non and re.search(r"\bservices?\b", text) and not re.search(r"\bconstruction\b", text):
        return False, trades
    if trades and not non:
        return True, trades
    if non and not trades:
        return False, trades
    if trades or hint:
        return True if trades else None, trades
    return None, trades
