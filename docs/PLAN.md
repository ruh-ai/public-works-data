# Public Works Data — Master Plan

**Status:** Approved direction, v1 (2026-12-10). Owners: Jesse, Chase. Research behind it: [`docs/research/01-landscape.md`](research/01-landscape.md).

**Pilot:** Washington, Oregon, Idaho and California (Idaho added 2026-12-10).
**Budget for now:** $0. Every service, data source and tool in this plan is free. Things that will cost money later are marked 💲 and are off by default.

---

## 1. What we're building

One automated pipeline feeds two databases:

1. **Projects database (for Ruh users).** Every construction bid opportunity we can reach, public and private. Each job is stored once, even when it's posted on several sites, along with its details and documents. Addenda, Q&A/RFI answers, date changes, plan holders and results are picked up **within 1 hour**. Ruh pulls this data through our API.
2. **Contractor database (for the Ruh sales team).** Every company that appears on those projects as a plan holder, bidder or awardee. Each company is matched to its state contractor license and given a bid history, then exported as lead lists for the internal CRM.

**Get the data first.** Lead scoring, curation and the Ruh UI come after the data exists.

## 2. Ground rules

1. **Platform first, not state first.** Most agencies post on a shared platform (OpenGov, Bonfire, PlanetBids, QuestCDN, Bid Express and others). One connector per platform covers every agency on it nationwide. Picking WA/OR/CA just decides which agencies we register first, and which long-tail city websites we cover first.
2. **Free only, for now.** We use:
   - only sources that are open, or that need a **free account registered honestly as Ruh**
   - free-tier or self-hosted infrastructure
   - no paid APIs at runtime

   Paid sources stay in the registry, marked `tier D` and disabled.
3. **Ruh is always itself.** Accounts are registered as Ruh, with a shared Ruh inbox. We never pose as a bidding contractor.
4. **Polite crawling.** We identify ourselves honestly, cap requests per domain, back off on errors, and cache everything. Being a good citizen keeps sources from blocking us.
5. **Everything is in the repo.** Code, schema, the source registry (as data files) and docs all live here, so Jesse, Chase and Claude sessions work from the same source of truth.

## 3. Source tiers

Every source in the registry carries one tier.

| Tier | Meaning | Free phase? | Examples |
|---|---|---|---|
| **A** | Official open data / API | ✅ | SAM.gov API (free key), DOT bid tabs, CanadaBuys/SEAO (later) |
| **B** | Public web pages, no login | ✅ | OpenGov portals, Bonfire listings, QuestCDN provider lists, CivicPlus `/Bids.aspx`, agency bid pages |
| **C** | Free account as Ruh | ✅ | PlanetBids (per agency), Bonfire/OpenGov documents, BidNet "Limited", CivCast, SAM.gov/PIEE docs |
| **D** | Paid (per download or subscription) | ❌ off | QuestCDN document downloads (~$22/project), Bid Express tiers, DemandStar beyond one agency, paid exchanges |
| **E** | Partnership only | ❌ later | Builders exchanges, association plan rooms, QuestCDN aggregator terms |

## 4. Pilot sources: WA, OR, ID, CA

This is the starting list. **Phase 0 verifies each one:** URL, tier, what's visible, and whether plan holders and results are published. Items marked (?) are not verified yet.

### Shared across all three states
- **SAM.gov** (federal, including USACE). Filter on place of performance = WA/OR/CA, NAICS 23xxxx and PSC Y/Z. *Tier A.*
- **OpenGov Procurement**, **Bonfire**, **BidNet Direct**, **DemandStar**, **QuestCDN** and **CivCast**. We enumerate every agency on each platform in our three states. *Tiers B/C.*
- **Long tail:** city, county and district websites, found from the CISA `.gov` domain list plus the Census government lists. We fingerprint CivicPlus `/Bids.aspx` and similar templates first.

### Washington
- **WSDOT** contract ads, plan holders and bid results (?)
- **WEBS**, the state's procurement system (?)
- **Washington DES** facilities projects (?)
- **Builders Exchange of Washington (BXWA).** Many agencies, e.g. Clark County, post plans, plan holders and addenda there. It's reported free for contractors to view; we need to confirm what Ruh can see. *Tier C or E.*
- QuestCDN agencies, e.g. Kelso and Lakewood. DemandStar agencies.
- **Contractor data (free):** L&I contractor, principal, bond and insurance datasets on data.wa.gov. **Prevailing-wage Intents and Affidavits** show who won public work and their subcontractors, statewide.

### Oregon
- **ODOT** construction lettings, plan holders and bid results (?)
- **OregonBuys**, the state procurement system (?)
- **Plan centers** listed by counties, e.g. Multnomah's list of local plan centers. *Tier C or E.*
- QuestCDN agencies, e.g. Coos Bay. Long-tail cities, counties and special districts.
- **Contractor data (free):** Oregon Construction Contractors Board (CCB) license data (open-data availability to be verified). BOLI prevailing-wage records (?).

### California
- **Caltrans** bid summaries and plan holder lists (`ppmoe.dot.ca.gov`, public)
- **Cal eProcure**, state agency bids (?)
- **PlanetBids:** 550+ agencies, CA-heavy. One account per agency. *Tier C.* This is the biggest single connector for CA.
- OpenGov and Bonfire agencies. University of California and CSU facilities. Transit, port, water and school districts.
- Regional exchanges such as SRBX (Sacramento) and Northern California exchanges. *Tier E, later.*
- **Contractor data (free):** CSLB **Master List** download (free; the paid full file is not used) and **DIR public works contractor registration** search.

### Idaho (added 2026-12-10, Chase; all unverified)
- **ITD** (Idaho Transportation Department) lettings, plan holders and bid results (?)
- **Idaho Division of Public Works (DPW)** state building projects (?)
- Cities, counties, school and highway districts. Long tail is mostly small towns; many have no website listed in Wikidata.
- **Contractor data (free):** Idaho DOPL contractor registration and public works contractor licenses (?)

**Phase 0 output:** `data/sources/wa.csv`, `or.csv`, `id.csv`, `ca.csv` (the registry seed), plus a coverage report: how many agencies each platform covers in our three states.

## 5. Architecture

```
 data/sources/*.csv ─► Source Registry (Postgres)
                            │  tier, platform, agency, schedule, health
                            ▼
                     Scheduler (adaptive: hot projects ~30 min, quiet sources daily)
                            ▼
                     Job queue (Postgres)
                            ▼
                     Fetch workers ── httpx; Playwright only for JS-only sites
                       │  per-domain rate limits, robots, retries
                       ▼
                     Snapshot store (content-hashed raw HTML/JSON/PDF)
                       │  unchanged? stop here (no downstream cost)
                       ▼
                     Connectors / parsers ─► Listings (what each source says)
                       ▼
                     Resolver ─► Canonical Projects  ◄─ dedup across sources
                       │          + Events (new, addendum, date change, Q&A, results)
                       │          + Documents (versioned, deduped by hash)
                       ▼
                     Participants ─► Companies ◄─ license data (CSLB, L&I, CCB)
                       ▼
                     REST API (Ruh + CRM pull)   ·   Health dashboard
```

### How the "within 1 hour" target is met for free
- Each source has a **next check time**. Projects within 14 days of bid date, or with recent changes, are checked every 30–60 min. Listing pages are checked hourly. Quiet sources are checked daily.
- A check is usually **one small request** (a listing page or JSON). The full parse, document download and everything downstream run **only when the content hash changes.**
- Rough load for three states: about 5–15k sources and a few thousand active projects. That's on the order of **1–5 requests/second**, which fits easily on one free VM.

### Deduplication
- A **listing** is what one source says. A **project** is the real job.
- Match on: agency + solicitation/bid number, then fuzzy title, location, bid date and document hashes. An identical plan set on two sites is a strong signal.
- Uncertain matches go to a review queue instead of merging automatically.
- When fields conflict, the agency's own posting wins.

### Change tracking
- Every change becomes an **event** row: project created, addendum posted, bid date changed, Q&A answered, plan holder added, results posted, awarded or cancelled.
- The API exposes `GET /events?since=` so Ruh can stay in sync incrementally.

### Documents
- Downloaded **only where free** (tiers A–C). Stored by content hash, so a file is kept once no matter how many sources share it. Versioned by addendum.
- Text is extracted once with PyMuPDF and kept permanently. That text is small and searchable, and useful for takeoff and trade tagging.
- **The free-tier storage limit is real.** All plan sets for three states won't fit in free storage. Each plan set is tens to hundreds of MB. Free-phase policy:
  1. Keep text, metadata and file lists for everything.
  2. Keep original files for **open** projects.
  3. Expire originals 60 days after the bid date. They can be fetched again from the source.

  When storage gets paid for (💲 roughly $0.015/GB-month on Cloudflare R2), we just stop expiring.

## 6. Tech stack (all free)

| Concern | Choice | Cost |
|---|---|---|
| Language | **Python 3.12** | Free |
| Fetching | `httpx` (async), **Playwright** for JS-only sites | Free |
| Parsing | `selectolax`/`lxml` for HTML, **PyMuPDF** for PDFs | Free |
| Database | **PostgreSQL 16**, self-hosted (`pg_trgm` for fuzzy matching, full-text search built in) | Free |
| Job queue + scheduler | **Postgres-based queue** (`SELECT … FOR UPDATE SKIP LOCKED`), no Redis/Temporal needed yet | Free |
| API | **FastAPI** | Free |
| File storage | Local disk on the VM → **Cloudflare R2 free tier** (10 GB) for backups and hot docs | Free (💲 beyond 10 GB) |
| Hosting | **Oracle Cloud "Always Free"** ARM VM (4 CPU, 24 GB RAM, 200 GB disk), everything in **Docker Compose** | Free |
| CI | **GitHub Actions** (tests and lint; private repos have included minutes) | Free |
| Monitoring | Health tables + a simple status page in the API; free **Uptime Kuma** container | Free |
| AI at build time | **Claude Code sessions** (existing subscription) to write connectors, parsers and source inventories | Already paid |
| AI at runtime | **None required.** Long-tail pages use rule-based extraction first. Optional: a small open-weights model on the VM. 💲 Claude Haiku later for hard pages (cheap, off by default) | Free |

**Why Oracle Always Free:** it's the only free tier big enough to run Postgres, crawlers and a headless browser together.

**Risks:**
- Oracle can reclaim idle free VMs. Ours won't be idle.
- Accounts sometimes need a card for identity verification, though it isn't charged.

**Fallback:** any spare machine running Docker. Because everything is in Docker Compose, the move to AWS or another paid host later is a config change, not a rewrite.

## 7. Data model (first cut)

```
agency            id, name, type (city/county/district/state/federal/private), state, fips, website
source            id, agency_id?, platform, url, tier, auth_required, schedule, next_check_at,
                  last_hash, last_changed_at, health, enabled, notes
snapshot          id, source_id, fetched_at, http_status, content_hash, storage_key
listing           id, source_id, external_id, url, raw_fields jsonb, first_seen, last_seen
project           id, title, agency_id, solicitation_no, description, location (+lat/lon),
                  state, county, bid_due_at, prebid_at, est_value, status, trades[], csi_divisions[],
                  is_public, created_at, updated_at
project_listing   project_id, listing_id, match_confidence
document          id, content_hash, filename, mime, bytes, text_key, storage_key?, expires_at
project_document  project_id, document_id, addendum_no, kind (plans/specs/addendum/bid_form/qa/results)
event             id, project_id, type, payload jsonb, occurred_at, detected_at
company           id, name, normalized_name, address, phone, email, website, state
company_license   company_id, state, board (CSLB/L&I/CCB), license_no, classifications[], status
participant       project_id, company_id, role (plan_holder/bidder/awardee/sub), bid_amount?, rank?, source_id
```

## 8. Build plan (weeks are estimates, starting now)

| Week | Deliverable | Done when |
|---|---|---|
| **1** | **Foundation:** repo skeleton, Docker Compose (Postgres + API + worker), schema/migrations, registry loader from CSV, queue + scheduler, polite fetcher + snapshot store, CI. **SAM.gov connector** (WA/OR/CA construction). | Federal construction bids for 3 states land in the DB hourly |
| **1–2** | **Phase 0 source inventory** (in parallel): enumerate platform agencies + DOT/state portals + long-tail sites for WA/OR/CA; verify tier and visibility | `data/sources/*.csv` committed with coverage report |
| **2** | **Platform connectors:** OpenGov, Bonfire (tier B). No QuestCDN connector: its terms ban scraping (see decisions log) | Every OpenGov/Bonfire agency in the 3 states is ingesting |
| **3** | **PlanetBids** (register Ruh per CA agency), **CivCast**, **BidNet** (free), **DOTs:** Caltrans, WSDOT, ODOT (plan holders + bid tabs) | CA platform coverage + all three DOTs |
| **4** | **Long tail:** CivicPlus/Granicus template parsers + generic rule-based extractor; **dedup resolver**; **events**; **document pipeline** | Cross-posted projects merge; addenda produce events |
| **5** | **REST API v1** (projects, documents, events, search) + health/status page; deploy to Oracle VM | Ruh can pull data; freshness < 1 hr measured |
| **5–6** | **Contractor DB:** participants from plan holders/bid tabs/awards; load CSLB, WA L&I, OR CCB; company matching; CSV/API export for the CRM | Lead list export of every bidder in 3 states |
| **6+** | Coverage measurement, auto-discovery of new sources, **private-jobs inbox** (forwarded ITBs parsed), state #4+ | — |

### Good ways to split the work
- **Chase** (or anyone who isn't coding):
  - registering Ruh accounts on platforms (PlanetBids agencies, BidNet, CivCast, SAM.gov API key)
  - checking what's visible after login
  - spot-checking coverage against what contractors actually see
- **Engineering / Claude sessions:** connectors, pipeline, API. Each connector is a self-contained task, so several sessions can build connectors in parallel on separate branches.
- **Jesse:** priorities, legal, partnerships (builders exchanges, QuestCDN), and later the decision on which paid items to turn on.

## 9. What we need to get started (all free)
1. **Oracle Cloud account** (Always Free) for hosting. Until then, everything runs locally in Docker.
2. **A shared Ruh inbox** for platform registrations and addenda notices (e.g. `bids@<ruh domain>`). Accounts must be registered as Ruh.
3. **SAM.gov account + public API key**, registered by Ruh.
4. **Network access for this cloud environment:** this Claude environment blocks most websites. As we build each connector, we add that site's host to the `public-works-data` environment's allowed hosts so it can be developed and tested here.
5. **Chase's GitHub access:** invite `RuhChaseRuh` to `ruh-ai/public-works-data`.

## 10. Free-phase limits (be honest about them)
- **No paid document downloads.** QuestCDN projects will have details, plan holders and results where visible, but not the plan sets.
- **Private jobs will be thin at first.** They mostly sit behind GC invite networks, paid exchanges and partnerships. The forwarded-invite inbox (week 6+) is the free path in.
- **No paid contact enrichment.** Contacts come from plan holder lists (which often include email and phone) and license records.
- **Single VM.** Fine for three states; expanding nationally will need 💲 more compute and storage.

## 11. Turn on later (💲, Jesse's call)
| Item | Unlocks | Rough cost |
|---|---|---|
| Object storage beyond 10 GB (R2/S3) | Keep every plan set forever | ~$15/TB-month |
| Claude Haiku at runtime | Better long-tail and PDF extraction, trade tagging | Low; usage-based |
| QuestCDN / exchange downloads or partnerships | Plan sets from paid sources | Per project or membership |
| Contact enrichment (Apollo/Clay/etc.) | Direct emails/phones for decision-makers | Per-record / subscription |
| More compute | National rollout | Scales with sources |

## 12. Decisions log
- **2026-12-10:**
  - Host details **and** documents ourselves (needed for takeoff). Legal handled by Jesse.
  - Ruh registers as itself, never as a fake bidder. Sources are split into open vs. login.
  - Freshness target: **≤ 1 hour**.
  - Scope: public **and** private construction jobs.
  - Geography: continental US → AK/HI → Canada.
  - Integration: this system exposes an **API**; Ruh and the internal CRM pull from it.
  - Lead scoring deferred; data first. Build fast.
  - **Pilot: WA, OR, CA.**
  - **Everything free for now.**
- **2026-12-10 (Chase, for Jesse to confirm):**
  - **Pilot adds Idaho: WA, OR, ID, CA.**
  - **No QuestCDN connector.** Hubexo's terms of use (last modified 2025-03-21, covers questcdn.com) ban robots, spiders and automated or manual monitoring or copying without written consent, and allow links to the homepage only. QuestCDN agencies get covered from the agency's own site and legal notices; direct QuestCDN data needs a written deal with Hubexo (Jesse's call). Same rule for every platform: read its terms before building a connector.
  - Platforms linked from an agency's own site are recorded, not fetched, until each one's terms are checked.
  - Work arrives by branch + PR; `main` changes only through a merged PR.
