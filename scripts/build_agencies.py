"""Build the agency list (cities, towns, counties) with official websites, from Wikidata.

Two groups:
  big    every US city with 100,000+ people (any state)
  state  every city, town and county in the pilot states (WA, OR, ID, CA)

Writes data/sources/agencies.csv. Public data only (names, populations, official websites).
Wikidata's query service is rate limited (currently 1 request/minute), so this sleeps between queries.

Usage: uv run python scripts/build_agencies.py
"""

import csv
import json
import time
import urllib.parse
from pathlib import Path

import httpx

ENDPOINT = "https://query.wikidata.org/sparql"
UA = "public-works-data/0.1 (Ruh bid feed discovery; polite, cached)"
OUT = Path(__file__).resolve().parents[1] / "data" / "sources" / "agencies.csv"
CACHE = Path(__file__).resolve().parents[1] / ".cache" / "wikidata"
PAUSE_S = 65

PILOT_STATES = {"WA": "Q1223", "OR": "Q824", "ID": "Q1221", "CA": "Q99"}
STATE_ABBR = {  # Wikidata English label -> postal code, for the nationwide big-city list
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
    "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID",
    "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA",
    "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN",
    "Mississippi": "MS", "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV",
    "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY", "North Carolina": "NC",
    "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
    "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX",
    "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA", "West Virginia": "WV",
    "Wisconsin": "WI", "Wyoming": "WY",
}
# city in the US, town in the US, county of the US, consolidated city-county
KINDS = {"Q1093829": "city", "Q15127012": "town", "Q47168": "county", "Q3301053": "city-county"}
VALUES_KINDS = " ".join(f"wd:{q}" for q in KINDS)

BIG_QUERY = f"""
SELECT ?item ?itemLabel ?kind (MAX(?p) AS ?pop) (SAMPLE(?s) AS ?site) (SAMPLE(?stL) AS ?state) WHERE {{
  VALUES ?kind {{ wd:Q1093829 wd:Q3301053 wd:Q15127012 }}
  ?item wdt:P31/wdt:P279* ?kind ; wdt:P1082 ?p .
  FILTER(?p >= 100000)
  OPTIONAL {{ ?item wdt:P856 ?s }}
  OPTIONAL {{ ?item wdt:P131+ ?st . ?st wdt:P31 wd:Q35657 ; rdfs:label ?stL . FILTER(lang(?stL) = 'en') }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}} GROUP BY ?item ?itemLabel ?kind
"""

STATE_QUERY = """
SELECT ?item ?itemLabel ?kind (MAX(?p) AS ?pop) (SAMPLE(?s) AS ?site) WHERE {{
  VALUES ?kind {{ {kinds} }}
  ?item wdt:P31/wdt:P279* ?kind ; wdt:P131+ wd:{state} .
  OPTIONAL {{ ?item wdt:P1082 ?p }}
  OPTIONAL {{ ?item wdt:P856 ?s }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}} GROUP BY ?item ?itemLabel ?kind
"""


def run(name: str, query: str, first: bool) -> list[dict]:
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / f"{name}.json"
    if cached.exists():
        return json.loads(cached.read_text())
    if not first:
        time.sleep(PAUSE_S)
    for attempt in range(4):
        r = httpx.get(ENDPOINT, params={"query": query, "format": "json"}, headers={"User-Agent": UA}, timeout=180)
        if r.status_code == 429:
            print(f"  rate limited, waiting {PAUSE_S}s", flush=True)
            time.sleep(PAUSE_S)
            continue
        r.raise_for_status()
        rows = r.json()["results"]["bindings"]
        cached.write_text(json.dumps(rows))
        return rows
    raise RuntimeError(f"Wikidata kept rate limiting on {name}")


def v(b: dict, key: str) -> str:
    return b.get(key, {}).get("value", "")


def main() -> None:
    agencies: dict[str, dict] = {}
    first = True

    def add(b: dict, state: str, group: str) -> None:
        qid = v(b, "item").rsplit("/", 1)[-1]
        pop = v(b, "pop")
        row = agencies.setdefault(qid, {
            "wikidata_id": qid, "name": v(b, "itemLabel"), "kind": KINDS.get(v(b, "kind").rsplit("/", 1)[-1], ""),
            "state": state, "population": int(float(pop)) if pop else "", "website": v(b, "site"), "groups": set(),
        })
        row["groups"].add(group)
        row["website"] = row["website"] or v(b, "site")
        row["state"] = row["state"] or state

    print("big cities (100k+)…", flush=True)
    for b in run("big", BIG_QUERY, first):
        add(b, STATE_ABBR.get(v(b, "state"), ""), "big100k")
    first = False
    for abbr, qid in PILOT_STATES.items():
        print(f"{abbr} cities, towns, counties…", flush=True)
        for b in run(f"state_{abbr}", STATE_QUERY.format(kinds=VALUES_KINDS, state=qid), first):
            add(b, abbr, f"pilot_{abbr}")

    rows = sorted(agencies.values(), key=lambda r: -(r["population"] or 0))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["wikidata_id", "name", "kind", "state", "population", "website", "groups"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "groups": ";".join(sorted(r["groups"]))})
    big = sum(1 for r in rows if "big100k" in r["groups"])
    print(f"wrote {len(rows)} agencies ({big} big cities) to {OUT}; {sum(1 for r in rows if r['website'])} have a website")


if __name__ == "__main__":
    main()
