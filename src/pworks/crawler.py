"""Scheduler + worker: pick due sources, run their connector, ingest results, reschedule adaptively."""
from __future__ import annotations

import logging
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from . import db
from .connectors import base as connectors
from .fetch import Fetcher
from .ingest import Stats, add_event, ingest_listing, needs_detail

log = logging.getLogger("pworks.crawler")


def claim_due_sources(limit: int = 10, platform: str | None = None, keys: list[str] | None = None,
                      force: bool = False) -> list[dict]:
    with db.connect(autocommit=True) as conn:
        cond = ["enabled", "(locked_until IS NULL OR locked_until < now())"]
        params: list = []
        if not force:
            cond.append("next_check_at <= now()")
        if platform:
            cond.append("platform = %s")
            params.append(platform)
        if keys:
            cond.append("key = ANY(%s)")
            params.append(keys)
        params.append(limit)
        return conn.execute(
            f"""UPDATE source SET locked_until = now() + interval '30 minutes'
                WHERE id IN (SELECT id FROM source WHERE {' AND '.join(cond)}
                             ORDER BY next_check_at LIMIT %s FOR UPDATE SKIP LOCKED)
                RETURNING *""",
            params,
        ).fetchall()


def next_interval(conn, source: dict, ok: bool) -> timedelta:
    """Adaptive schedule: sources with bids due soon are checked every 30 min, others hourly; failures back off."""
    if not ok:
        fails = source["consecutive_failures"] + 1
        return timedelta(minutes=min(15 * 2 ** min(fails, 6), 24 * 60))
    base = timedelta(minutes=source["interval_minutes"])
    hot = conn.execute(
        """SELECT 1 FROM listing l JOIN project p ON p.id = l.project_id
           WHERE l.source_id = %s AND p.bid_due_at BETWEEN now() AND now() + interval '14 days' LIMIT 1""",
        (source["id"],),
    ).fetchone()
    return min(base, timedelta(minutes=30)) if hot else base


def crawl_source(source: dict, max_details: int | None = None) -> dict:
    conn = db.connect()
    stats = Stats()
    run_id = conn.execute("INSERT INTO crawl_run (source_id) VALUES (%s) RETURNING id", (source["id"],)).fetchone()["id"]
    conn.commit()
    http = Fetcher(source["id"], conn)
    ok, err = True, None
    seen: set[str] = set()
    try:
        conn_cls = connectors.get(source["platform"])
        connector = conn_cls(source)
        details = 0
        for lst in connector.list(http):
            seen.add(lst.external_id)
            if (max_details is None or details < max_details) and needs_detail(conn, source["id"], lst, connector.hot_days):
                try:
                    lst = connector.detail(http, lst)
                    details += 1
                except Exception as e:  # detail failures shouldn't kill the crawl
                    log.warning("detail failed %s %s: %s", source["key"], lst.external_id, e)
            ingest_listing(conn, source, lst, stats)
            conn.commit()
        # listings that disappeared from a full listing
        if connector.config.get("full_listing", True) and seen:
            gone = conn.execute(
                """UPDATE listing SET removed_at = now() WHERE source_id = %s AND removed_at IS NULL
                   AND NOT (external_id = ANY(%s)) RETURNING id, project_id""",
                (source["id"], list(seen)),
            ).fetchall()
            for g in gone:
                add_event(conn, stats, "listing_removed", g["project_id"], g["id"], source["id"], {})
    except Exception as e:
        ok = False
        err = f"{type(e).__name__}: {e}"
        log.error("crawl failed %s: %s\n%s", source["key"], err, traceback.format_exc())
        conn.rollback()
    finally:
        http.close()
    interval = next_interval(conn, source, ok)
    changed = stats.new + stats.changed > 0
    conn.execute(
        """UPDATE source SET locked_until = NULL, last_check_at = now(), next_check_at = now() + %s,
               last_success_at = CASE WHEN %s THEN now() ELSE last_success_at END,
               last_changed_at = CASE WHEN %s THEN now() ELSE last_changed_at END,
               last_error = %s, consecutive_failures = CASE WHEN %s THEN 0 ELSE consecutive_failures + 1 END,
               last_listing_count = CASE WHEN %s THEN %s ELSE last_listing_count END
           WHERE id = %s""",
        (interval, ok, ok and changed, err, ok, ok, len(seen), source["id"]),
    )
    conn.execute(
        """UPDATE crawl_run SET finished_at = now(), ok = %s, requests = %s, listings = %s, new_listings = %s,
               changed_listings = %s, events = %s, error = %s WHERE id = %s""",
        (ok, http.requests, stats.listings, stats.new, stats.changed, stats.events, err, run_id),
    )
    conn.commit()
    conn.close()
    result = {"source": source["key"], "ok": ok, "listings": stats.listings, "new": stats.new,
              "changed": stats.changed, "events": stats.events, "requests": http.requests, "error": err}
    log.info("crawled %s", result)
    return result


def sweep_statuses() -> int:
    """Close projects whose bid date has passed (sources often don't update status)."""
    with db.connect() as conn:
        rows = conn.execute(
            """UPDATE project SET status = 'closed', updated_at = now()
               WHERE status = 'open' AND bid_due_at < now() - interval '1 day' RETURNING id""").fetchall()
        for r in rows:
            conn.execute("INSERT INTO event (project_id, type, payload) VALUES (%s, 'status_changed', %s)",
                         (r["id"], db.J({"field": "status", "old": "open", "new": "closed", "reason": "bid date passed"})))
    return len(rows)


def run_once(limit: int = 50, workers: int = 4, **kw) -> list[dict]:
    max_details = kw.pop("max_details", None)
    sweep_statuses()
    sources = claim_due_sources(limit=limit, **kw)
    if not sources:
        return []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(lambda s: crawl_source(s, max_details=max_details), sources))


def run_forever(workers: int = 4, poll_seconds: int = 30) -> None:
    log.info("scheduler started (workers=%s)", workers)
    while True:
        results = run_once(limit=workers * 4, workers=workers)
        if not results:
            time.sleep(poll_seconds)
