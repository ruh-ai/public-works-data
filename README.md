# Public Works Data

Ruh's system for collecting construction bid opportunities (public and private) into one deduplicated, near-real-time
database, plus a database of the contractors who bid on them.

- **Master plan:** [docs/PLAN.md](docs/PLAN.md) · **Research:** [docs/research/](docs/research/) · **Status:** [docs/STATUS.md](docs/STATUS.md)
- Pilot: Washington, Oregon, California. Budget for now: free.

## Run it (dev, in the Claude cloud environment or any Linux box with Postgres 16)

```bash
service postgresql start
sudo -u postgres psql -c "CREATE USER pw WITH PASSWORD 'pw' SUPERUSER;" -c "CREATE DATABASE pworks OWNER pw;"
uv venv && uv pip install -e ".[dev]"
.venv/bin/pworks bootstrap                 # schema + load data/sources/*.csv
.venv/bin/pworks crawl --all               # crawl every enabled source once (takes a while)
.venv/bin/pworks load-licenses             # WA L&I + OR CCB (+ CA CSLB if the file is present)
.venv/bin/pworks match-licenses            # link contractors to license records
.venv/bin/pworks serve                     # web viewer + API on http://localhost:8000  (API docs at /docs)
.venv/bin/pworks run                       # scheduler: keeps crawling as sources come due (≤1h freshness)
.venv/bin/pworks export                    # static HTML snapshot -> var/export/index.html
```

`pworks -h` lists everything else (`discover`, `docs`, `stats`, `platforms`, `reset-db`).
Tests: `.venv/bin/pytest` (needs a `pworks_test` database).

## How it's organized

| Path | What |
|---|---|
| `data/sources/*.csv` | The source registry (one row per place we crawl). Reviewed data, committed. |
| `src/pworks/connectors/` | One connector per platform: `civicplus`, `opengov`, `caltrans`/`wsdot`/`odot` (`dots.py`), `samgov` |
| `src/pworks/ingest.py` | Listings → canonical projects: dedup across sources, change events, documents, plan holders/bidders → companies |
| `src/pworks/crawler.py` | Scheduler/worker (adaptive: 30 min near bid dates, hourly otherwise) |
| `src/pworks/licenses.py` | State license loaders + company↔license matching |
| `src/pworks/api.py` | REST API (`/api/projects`, `/api/events?since_id=`, `/api/companies`, …) + simple web viewer |
| `src/pworks/migrations/` | Database schema |

## Adding a connector

1. Write `src/pworks/connectors/<platform>.py` with a `Connector` subclass (`list()` yields cheap summary `Listing`s;
   `detail()` fills documents/participants and is only called for new, changed or near-deadline listings).
2. Add rows to `data/sources/<platform>.csv`, run `pworks load-sources`, then `pworks crawl --platform <platform> --all`.
