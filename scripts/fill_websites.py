"""Fill in missing websites in data/sources/agencies.csv.

Some Wikidata items keep their official website at a non-"best" rank, which the main query skips.
This asks again for those items, accepting any rank. Usage: uv run python scripts/fill_websites.py
"""

import csv
import time
from pathlib import Path

import httpx

from build_agencies import ENDPOINT, OUT, UA

rows = list(csv.DictReader(OUT.open()))
missing = [r["wikidata_id"] for r in rows if not r["website"]]
found: dict[str, str] = {}
for i in range(0, len(missing), 150):
    ids = " ".join(f"wd:{q}" for q in missing[i:i + 150])
    query = f"SELECT ?item (SAMPLE(?s) AS ?site) WHERE {{ VALUES ?item {{ {ids} }} ?item p:P856/ps:P856 ?s . }} GROUP BY ?item"
    for _ in range(4):
        r = httpx.get(ENDPOINT, params={"query": query, "format": "json"}, headers={"User-Agent": UA}, timeout=180)
        if r.status_code == 429:
            time.sleep(65)
            continue
        r.raise_for_status()
        for b in r.json()["results"]["bindings"]:
            found[b["item"]["value"].rsplit("/", 1)[-1]] = b["site"]["value"]
        break
    time.sleep(65)
for r in rows:
    if not r["website"] and r["wikidata_id"] in found:
        r["website"] = found[r["wikidata_id"]]
with OUT.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(f"filled {len(found)} of {len(missing)} missing websites; {sum(1 for r in rows if not r['website'])} still missing")
