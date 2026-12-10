"""Load the source registry from data/sources/*.csv into the database (idempotent)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from . import config, db
from .db import J

COLUMNS = ["key", "platform", "name", "url", "state", "tier", "priority", "interval_minutes", "enabled", "config"]


def read_csvs(directory: Path | None = None) -> list[dict]:
    rows = []
    for f in sorted((directory or config.SOURCES_DIR).glob("*.csv")):
        with f.open(newline="") as fh:
            for r in csv.DictReader(fh):
                if not r.get("key") or r["key"].startswith("#"):
                    continue
                r["_file"] = f.name
                rows.append(r)
    return rows


def load(directory: Path | None = None) -> dict:
    rows = read_csvs(directory)
    n_new = n_upd = 0
    with db.connect() as conn:
        for r in rows:
            cfg = json.loads(r.get("config") or "{}")
            enabled = str(r.get("enabled", "true")).strip().lower() not in ("false", "0", "no", "")
            tier = (r.get("tier") or "B").strip().upper()[:1]
            if tier in ("D", "E"):
                enabled = False  # free phase: paid/partnership sources stay off
            res = conn.execute(
                """INSERT INTO source (key, platform, name, url, state, tier, priority, interval_minutes, enabled, config)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (key) DO UPDATE SET platform=EXCLUDED.platform, name=EXCLUDED.name, url=EXCLUDED.url,
                     state=EXCLUDED.state, tier=EXCLUDED.tier, priority=EXCLUDED.priority,
                     interval_minutes=EXCLUDED.interval_minutes, enabled=EXCLUDED.enabled, config=EXCLUDED.config
                   RETURNING (xmax = 0) AS inserted""",
                (r["key"].strip(), r["platform"].strip(), r["name"].strip(), r["url"].strip(),
                 (r.get("state") or "").strip().upper() or None, tier, int(r.get("priority") or 50),
                 int(r.get("interval_minutes") or 60), enabled, J(cfg)),
            ).fetchone()
            if res["inserted"]:
                n_new += 1
            else:
                n_upd += 1
    return {"rows": len(rows), "new": n_new, "updated": n_upd}


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            r = dict(r)
            if isinstance(r.get("config"), dict):
                r["config"] = json.dumps(r["config"], separators=(",", ":"))
            w.writerow(r)
