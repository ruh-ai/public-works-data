# Public Works Data

Ruh's system for collecting every construction bid opportunity (public and private) into one deduplicated, near-real-time database, plus a database of the contractors who bid on them.

- **Master plan:** [docs/PLAN.md](docs/PLAN.md)
- **Research:** [docs/research/](docs/research/)

Pilot: Washington, Oregon, Idaho, California. Budget for now: free.

> **This repo is public.** Never commit contact or lead data, logins, API keys, or private server addresses.

## What works today: agency list + bid RSS feeds

| Step | Script | Output |
|---|---|---|
| 1. List agencies (every US city with 100k+ people, plus every city, town and county in WA/OR/ID/CA) with official websites, from Wikidata | `scripts/build_agencies.py`, then `scripts/fill_websites.py` | `data/sources/agencies.csv` |
| 2. Visit each agency's website: find bid RSS feeds, its bids page, its website builder, and the bid platforms it links to | `scripts/scan.py --group big100k` / `--group pilot` | Supabase schema `public_works` (`agency`, `source`, `listing`) and `data/sources/rss.csv` |
| 3. Re-read every bid feed and save new or changed bids (run hourly) | `scripts/refresh_feeds.py` | `public_works.listing`; read it via the `public_works.bid_listing` view |

Rules the scanner follows:
- It reads `robots.txt` and skips anything disallowed. It identifies itself as `RuhPublicWorksBot`. About 25 sites are in flight at once, one request at a time per site.
- **Bid platforms (QuestCDN, PlanetBids, Bonfire, …) are only noted, never fetched.** We record them when an agency's own site links to them. QuestCDN's terms ban scraping, automated monitoring and deep links, so it gets no connector.
- A feed counts as "bids" only when its own title says so. The standard CivicPlus bid-feed address often returns a general "Pages" feed instead.

### Setup

```bash
uv sync
uv run pytest
```

The database is the self-hosted Supabase. Its Postgres port is closed, so SQL goes over HTTPS to the Studio query endpoint:
- `PWD_STUDIO_QUERY_URL` (environment variable): the endpoint address. Kept out of this public repo.
- Keychain items `SUPABASE_MCP_USER` / `SUPABASE_MCP_PASSWORD`: the dashboard login.

Everything is written to the `public_works` schema only. `db/schema.sql` is safe to run again.
