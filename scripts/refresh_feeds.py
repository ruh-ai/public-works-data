"""Re-read every enabled bid feed in Supabase and save new or changed bids.

This is the part that keeps the data fresh. Run it on a timer (hourly fits PLAN.md's 1-hour target).
Usage: uv run python scripts/refresh_feeds.py
"""

from __future__ import annotations

import asyncio
import datetime as dt

import feedparser
import httpx

from pubworks.db import SCHEMA, Studio, literal
from pubworks.discover import UA
from pubworks.ingest import listing_rows


async def pull(urls: list[str]):
    sem = asyncio.Semaphore(20)
    async with httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True, timeout=20) as c:
        async def one(u):
            async with sem:
                try:
                    r = await c.get(u)
                    r.raise_for_status()
                    return u, feedparser.parse(r.content), None
                except httpx.HTTPError as e:
                    return u, None, type(e).__name__
        return await asyncio.gather(*(one(u) for u in urls))


def main() -> None:
    db = Studio()
    urls = [r["url"] for r in db.sql(f"select url from {SCHEMA}.source where enabled and is_bids")]
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    before = db.sql(f"select count(*)::int as n from {SCHEMA}.listing")[0]["n"]
    rows, errors = {}, 0
    for url, parsed, err in asyncio.run(pull(urls)):
        if err:
            errors += 1
            db.sql(f"update {SCHEMA}.source set last_checked_at = {literal(now)}, last_error = {literal(err)} "
                   f"where url = {literal(url)}")
            continue
        for row in listing_rows(url, parsed):
            row["last_seen"] = now
            rows[(row["feed_url"], row["external_id"])] = row
    db.upsert("listing", list(rows.values()), "feed_url, external_id",
              ["title", "url", "summary", "published_at", "last_seen"])
    db.sql(f"update {SCHEMA}.source set last_checked_at = {literal(now)}, last_error = null "
           f"where enabled and is_bids and (last_error is null or last_checked_at < {literal(now)})")
    after = db.sql(f"select count(*)::int as n from {SCHEMA}.listing")[0]["n"]
    print(f"feeds read: {len(urls) - errors} of {len(urls)} | bids seen: {len(rows)} | new bids: {after - before}")


if __name__ == "__main__":
    main()
