"""Command line: `pworks <command>`. Run `pworks -h` for help."""
from __future__ import annotations

import argparse
import json
import logging
import sys

from . import db


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pworks", description="Ruh public works data pipeline")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("migrate", help="create/upgrade the database schema")
    sub.add_parser("reset-db", help="DROP everything and recreate the schema")
    sub.add_parser("load-sources", help="load data/sources/*.csv into the source registry")
    sub.add_parser("bootstrap", help="migrate + load sources (rebuild a fresh dev DB)")

    c = sub.add_parser("crawl", help="crawl sources once")
    c.add_argument("--platform")
    c.add_argument("--key", action="append", help="source key (repeatable)")
    c.add_argument("--state")
    c.add_argument("--all", action="store_true", help="ignore schedule; crawl every matching source now")
    c.add_argument("--limit", type=int, default=1000)
    c.add_argument("--workers", type=int, default=6)
    c.add_argument("--max-details", type=int, default=None, help="cap detail fetches per source (fast demo runs)")

    r = sub.add_parser("run", help="run the scheduler forever (crawls sources as they come due)")
    r.add_argument("--workers", type=int, default=6)

    s = sub.add_parser("serve", help="run the API + web viewer")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=8000)

    sub.add_parser("stats", help="print summary counts")
    sub.add_parser("reclassify", help="recompute every project's canonical fields + construction/trade tags")
    sub.add_parser("platforms", help="list available connectors")

    lic = sub.add_parser("load-licenses", help="load state contractor license data (CA CSLB, WA L&I, OR CCB)")
    lic.add_argument("--state", action="append", choices=["CA", "WA", "OR"])
    sub.add_parser("match-licenses", help="link companies to license records")

    ex = sub.add_parser("export", help="write a static HTML snapshot (for sharing)")
    ex.add_argument("--out", default="var/export/index.html")

    dc = sub.add_parser("discover", help="find bid pages on .gov sites (CivicPlus) and write a registry CSV")
    dc.add_argument("--state", action="append", default=None)
    dc.add_argument("--out", default="data/sources/civicplus.csv")

    d = sub.add_parser("docs", help="download free documents + extract text")
    d.add_argument("--limit", type=int, default=50)

    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if a.cmd == "migrate":
        print("applied:", db.migrate() or "nothing (up to date)")
    elif a.cmd == "reset-db":
        db.reset(); print("applied:", db.migrate())
    elif a.cmd == "load-sources":
        from . import registry
        print(registry.load())
    elif a.cmd == "bootstrap":
        from . import registry
        print("migrations:", db.migrate() or "up to date")
        print("sources:", registry.load())
    elif a.cmd == "crawl":
        from . import crawler
        keys = a.key
        if a.state:
            with db.connect() as conn:
                keys = [r["key"] for r in conn.execute("SELECT key FROM source WHERE state = %s", (a.state.upper(),))]
        res = crawler.run_once(limit=a.limit, workers=a.workers, platform=a.platform, keys=keys, force=a.all,
                               max_details=a.max_details)
        ok = sum(r["ok"] for r in res)
        print(f"crawled {len(res)} sources ({ok} ok, {len(res) - ok} failed); "
              f"listings={sum(r['listings'] for r in res)} new={sum(r['new'] for r in res)} "
              f"changed={sum(r['changed'] for r in res)} events={sum(r['events'] for r in res)}")
        for r in res:
            if not r["ok"]:
                print("  FAIL", r["source"], r["error"][:200])
    elif a.cmd == "run":
        from . import crawler
        crawler.run_forever(workers=a.workers)
    elif a.cmd == "serve":
        import uvicorn
        uvicorn.run("pworks.api:app", host=a.host, port=a.port)
    elif a.cmd == "stats":
        from . import queries
        with db.connect() as conn:
            print(json.dumps(queries.stats(conn), indent=2, default=str))
    elif a.cmd == "reclassify":
        from .ingest import refresh_project
        with db.connect() as conn:
            ids = [r["id"] for r in conn.execute("SELECT id FROM project")]
            for i in ids:
                refresh_project(conn, i)
        print(f"reclassified {len(ids)} projects")
    elif a.cmd == "platforms":
        from .connectors import base
        print("\n".join(base.platforms()))
    elif a.cmd == "load-licenses":
        from . import licenses
        for st in a.state or ["CA", "WA", "OR"]:
            print(st, licenses.load(st))
    elif a.cmd == "match-licenses":
        from . import licenses
        print(licenses.match_companies())
    elif a.cmd == "export":
        from . import export
        print(export.write(a.out))
    elif a.cmd == "discover":
        from . import discover, registry
        from pathlib import Path
        rows = discover.discover_civicplus([x.upper() for x in (a.state or ["WA", "OR", "CA"])])
        registry.write_csv(Path(a.out), sorted(rows, key=lambda r: (r["state"], r["name"])))
        print(f"found {len(rows)} CivicPlus bid pages -> {a.out}")
    elif a.cmd == "docs":
        from . import documents
        print(documents.process(a.limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
