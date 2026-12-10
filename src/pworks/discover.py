"""Source discovery: find bid pages on government websites.

Seeds from the CISA .gov domain list (city/county/special district/school district in our states) and probes
for known bid-page templates. Writes registry CSV rows; review and commit them under data/sources/.
"""
from __future__ import annotations

import csv
import io
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx

from . import config
from .connectors.civicplus import looks_like_civicplus_bids

log = logging.getLogger("pworks.discover")
DOTGOV = "https://raw.githubusercontent.com/cisagov/dotgov-data/main/current-full.csv"
KINDS = {"City", "County", "Special district", "School district", "State or territory"}


def dotgov_domains(states: list[str]) -> list[dict]:
    text = httpx.get(DOTGOV, timeout=60, follow_redirects=True).text
    return [r for r in csv.DictReader(io.StringIO(text)) if r["State"] in states and r["Domain type"] in KINDS]


def probe_civicplus(domain: str) -> str | None:
    with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=15, follow_redirects=True) as c:
        for host in (f"www.{domain}", domain):
            url = f"https://{host}/Bids.aspx"
            try:
                r = c.get(url)
            except httpx.HTTPError:
                continue
            if r.status_code == 200 and looks_like_civicplus_bids(r.text):
                return str(r.url).split("?")[0]
    return None


def discover_civicplus(states: list[str], workers: int = 16) -> list[dict]:
    domains = dotgov_domains(states)
    log.info("probing %d domains", len(domains))

    def check(r):
        url = probe_civicplus(r["Domain name"].lower())
        return (r, url)

    found = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for r, url in ex.map(check, domains):
            if url:
                d = r["Domain name"].lower()
                found.append({
                    "key": f"civicplus:{d}", "platform": "civicplus", "name": r["Organization name"], "url": url,
                    "state": r["State"], "tier": "B", "priority": 90, "interval_minutes": 60, "enabled": "true",
                    "config": {"agency": r["Organization name"], "city": r["City"], "kind": r["Domain type"]},
                })
    return found
