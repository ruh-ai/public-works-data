# Status: v0.1 prototype (2026-12-10)

**Live snapshot (private to Jesse; share from its page):** https://claude.ai/artifact/75NkmsAE8xHTaX4suPfLZR

## What works end to end
- **Crawling:** 337 sources are enabled across WA/OR/CA. They are crawled politely at 1 request/second per host, with an honest User-Agent, and every fetched page is snapshotted.
- **Deduplication:** a job posted on several sources becomes one project. Matching is by solicitation number, then by title plus bid date or agency.
- **Change events:** every re-crawl records what changed (addenda, bid-date changes, new plan holders, results, awards, status), and Ruh syncs from `GET /api/events?since_id=`.
- **Contractor database:** plan holders, bidders, awardees and subcontractors become companies with contacts. They are linked to state license records: 161,669 WA L&I and 45,852 OR CCB.
- **API + viewer:** `pworks serve` provides a REST API and a simple web viewer. `pworks export` writes a static snapshot page.
- **Scheduler:** `pworks run` checks hot sources (bids due within 14 days) every 30 minutes and the rest hourly, with backoff on failures.

## First full crawl (2026-12-10)
| | Count |
|---|---|
| Projects | 3,580 (1,968 construction, 327 open construction) |
| By state (total / open) | CA 2,595 / 422 · WA 605 / 106 · OR 380 / 40 |
| Projects found on more than one source (merged) | 16 |
| Documents indexed | 17,460 |
| Companies seen on projects | 22,636 (22,624 with a phone or email; 1,351 linked to a state license) |
| Plan holder / bidder / award records | 68,362 |
| Sources OK / enabled | 337 / 337 |

## Connectors
| Connector | Sources | Notes |
|---|---|---|
| `civicplus` | 197 city/county/district sites | Found automatically from the CISA .gov list (`pworks discover`) |
| `opengov` | 137 agencies | Public JSON API; docs recorded as metadata (decision pending) |
| `caltrans`, `wsdot`, `odot` | 3 | Plan holders (Caltrans, WSDOT), public docs (Caltrans specs/addenda, WSDOT plans/specs), bid results / awards |
| `samgov` | 3 (disabled) | Needs `SAM_API_KEY` |
| Not crawled | 138 | PlanetBids (bot-blocked), QuestCDN + Bonfire (robots.txt). See `docs/research/02-sources.md` |

## Known gaps / next steps
1. **Decisions for Jesse:** PlanetBids access, QuestCDN/Bonfire partnerships, OpenGov document downloads, free Ruh accounts (SAM.gov key, ODOT eBIDS).
2. **CA CSLB license file:** download it by hand (their site blocks scripts), put it in `var/licenses/ca_cslb_master.csv`, then run `pworks load-licenses --state CA`.
3. **More contractor data:** WA prevailing-wage intents/affidavits (every prime and sub on WA public works); WSDOT bid-tab and ODOT PBR PDFs (full bidder lists).
4. **More coverage:** CivicPlus discovery beyond .gov domains; Granicus/Revize templates; state portals (WEBS, OregonBuys, Cal eProcure).
5. **Classifier:** the construction filter is rule-based (`normalize.py`), so false positives and negatives are expected. Tune it with real examples.
6. **Hosting:** dev only for now. An always-on host is needed for 24/7 crawling (see PLAN §6).
