"""Scan agency websites for bid feeds, save what's found to Supabase, and pull the bids from every bid feed.

Usage:
  uv run python scripts/scan.py --group big100k            # the 100k+ cities first
  uv run python scripts/scan.py --group pilot              # every city/town/county in WA, OR, ID, CA
  uv run python scripts/scan.py --group big100k --limit 20 # a quick trial

Polite: robots.txt respected, one request at a time per website, about 25 websites in flight overall.
Also writes data/sources/rss.csv (public feed URLs only).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import datetime as dt
from pathlib import Path

import feedparser
import httpx

from pubworks.db import Studio
from pubworks.discover import UA, Fetcher, discover
from pubworks.ingest import listing_rows

ROOT = Path(__file__).resolve().parents[1]
AGENCIES = ROOT / "data" / "sources" / "agencies.csv"
RSS_CSV = ROOT / "data" / "sources" / "rss.csv"
CONCURRENCY = 25


def load_agencies(group: str, limit: int | None) -> list[dict]:
    rows = list(csv.DictReader(AGENCIES.open()))
    if group == "pilot":
        rows = [r for r in rows if "pilot_" in r["groups"]]
    else:
        rows = [r for r in rows if group in r["groups"].split(";")]
    return rows[:limit] if limit else rows


async def scan(agencies: list[dict]) -> list[tuple[dict, object]]:
    sem = asyncio.Semaphore(CONCURRENCY)
    done = 0
    results = []
    limits = httpx.Limits(max_connections=CONCURRENCY * 2)
    async with httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True, timeout=20, limits=limits) as client:
        fetcher = Fetcher(client)

        async def one(a: dict):
            nonlocal done
            async with sem:
                d = await discover(fetcher, a["website"]) if a["website"] else None
            done += 1
            if done % 50 == 0 or done == len(agencies):
                print(f"  {done} of {len(agencies)} websites checked", flush=True)
            results.append((a, d))

        await asyncio.gather(*(one(a) for a in agencies))
    return results


def pg_array(items: list[str]) -> list[str] | None:
    return items or None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", required=True, help="big100k or pilot")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()

    agencies = load_agencies(args.group, args.limit)
    print(f"scanning {len(agencies)} agencies ({args.group})", flush=True)
    results = asyncio.run(scan(agencies))
    now = dt.datetime.now(dt.timezone.utc).isoformat()

    db = Studio()
    db.sql((ROOT / "db" / "schema.sql").read_text())

    agency_rows, source_rows, feeds_to_pull = [], [], []
    for a, d in results:
        agency_rows.append({
            "wikidata_id": a["wikidata_id"], "name": a["name"], "kind": a["kind"] or None, "state": a["state"] or None,
            "population": int(a["population"]) if a["population"] else None, "website": a["website"] or None,
            "groups": "{" + ",".join(a["groups"].split(";")) + "}",
            "builder": (d.builder or None) if d else None,
            "platforms": ("{" + ",".join(d.platforms) + "}") if d and d.platforms else None,
            "bid_pages": ("{" + ",".join('"' + p.replace('"', '') + '"' for p in d.bid_pages) + "}") if d and d.bid_pages else None,
            "scan_status": d.status if d else "no_website", "scanned_at": now, "updated_at": now,
        })
        for f in (d.feeds if d else []):
            source_rows.append({"url": f.url, "agency_id": a["wikidata_id"], "kind": "rss", "title": f.title[:300],
                                "is_bids": f.is_bids, "tier": "B", "last_checked_at": now, "last_entries": f.entries})
            if f.is_bids:
                feeds_to_pull.append(f.url)

    # Arrays go in as Postgres array literals, so cast those columns.
    db.upsert("agency", agency_rows, "wikidata_id",
              ["name", "kind", "state", "population", "website", "groups", "builder", "platforms", "bid_pages",
               "scan_status", "scanned_at", "updated_at"])
    # agency.groups etc. are text[]; literal strings like '{a,b}' are accepted for text[] columns.
    seen = set()
    source_rows = [s for s in source_rows if not (s["url"] in seen or seen.add(s["url"]))]
    db.upsert("source", source_rows, "url", ["agency_id", "title", "is_bids", "last_checked_at", "last_entries"])

    # Pull bids from every bid feed found.
    listings = []
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=20) as c:
        for url in feeds_to_pull:
            try:
                parsed = feedparser.parse(c.get(url).content)
                listings += listing_rows(url, parsed)
            except httpx.HTTPError as e:
                print(f"  could not read {url}: {type(e).__name__}")
    for row in listings:
        row["last_seen"] = now
    uniq = {}
    for row in listings:
        uniq[(row["feed_url"], row["external_id"])] = row
    db.upsert("listing", list(uniq.values()), "feed_url, external_id", ["title", "url", "summary", "published_at", "last_seen"])

    # Public summary file for the repo: feed URLs only.
    existing = {}
    if RSS_CSV.exists():
        existing = {r["feed_url"]: r for r in csv.DictReader(RSS_CSV.open())}
    names = {a["wikidata_id"]: a for a, _ in results}
    for s in source_rows:
        a = names[s["agency_id"]]
        existing[s["url"]] = {"state": a["state"], "agency": a["name"], "kind": a["kind"], "feed_url": s["url"],
                              "feed_title": s["title"], "is_bids": s["is_bids"], "entries": s["last_entries"]}
    with RSS_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["state", "agency", "kind", "feed_url", "feed_title", "is_bids", "entries"])
        w.writeheader()
        for r in sorted(existing.values(), key=lambda r: (r["state"] or "", r["agency"])):
            w.writerow(r)

    ok = sum(1 for _, d in results if d and d.status == "ok")
    with_bid_feed = sum(1 for _, d in results if d and d.bid_feeds)
    no_site = sum(1 for _, d in results if d is None)
    builders = {}
    platforms = {}
    for _, d in results:
        if d and d.builder:
            builders[d.builder] = builders.get(d.builder, 0) + 1
        for p in (d.platforms if d else []):
            platforms[p] = platforms.get(p, 0) + 1
    print(f"\nagencies: {len(results)} | no website on file: {no_site} | site reached: {ok}")
    print(f"agencies with a bid feed: {with_bid_feed} | bid feeds: {len(feeds_to_pull)} | bids pulled: {len(uniq)}")
    print("website builders:", dict(sorted(builders.items(), key=lambda x: -x[1])))
    print("bid platforms linked:", dict(sorted(platforms.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
