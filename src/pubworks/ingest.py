"""Turn a parsed RSS/Atom feed into listing rows (one row per bid notice)."""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib


def _when(entry) -> str | None:
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    if not t:
        return None
    return dt.datetime.fromtimestamp(calendar.timegm(t), tz=dt.timezone.utc).isoformat()


def listing_rows(feed_url: str, parsed) -> list[dict]:
    rows = []
    for e in parsed.entries:
        link = e.get("link", "") or ""
        title = (e.get("title", "") or "").strip()
        external_id = e.get("id") or link or hashlib.sha1(f"{title}|{_when(e)}".encode()).hexdigest()
        rows.append({
            "feed_url": feed_url,
            "external_id": external_id,
            "title": title,
            "url": link,
            "summary": (e.get("summary", "") or "")[:4000],
            "published_at": _when(e),
        })
    return rows
