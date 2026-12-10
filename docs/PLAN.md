# Public Works Data — Vision, Architecture & Plan

Status: **draft for discussion** (Jesse + Chase). Decisions made so far are in section 7.

---

## 1. What we're building (in one paragraph)

Companies like Dodge, ConstructConnect, BidNet, Onvia/GovWin and others make money by finding every place in the U.S. where construction work is put out to bid, pulling the bid information into one database, and charging contractors to see it. We want to build the same capability ourselves, automated with a mix of conventional crawlers and AI. It would feed **two products from one pipeline**:

1. **Projects database (for Ruh users).** Every open public (and accessible private) construction bid opportunity, deduplicated across sources and kept in sync in near real time as addenda, RFIs, bid date changes and results are posted. Ruh subcontractors, GCs and owners can find and bid on work without leaving Ruh.
2. **Contractor database (for the Ruh sales team).** Every company that shows up on those projects as a plan holder, bidder, awardee or listed sub. These companies are enriched with contacts, firmographics and their bidding history, then turned into prioritized lead lists. Someone who bid three municipal paving jobs last month is a warm, verified prospect.

We roll it out **one state at a time**, ending with all 50 states plus DC and the territories. Over time that's roughly 100k–500k monitored sources.

## 2. Why this is feasible (key insights)

- **Sources are concentrated more than they look.** The U.S. has about 90,000 local governments: counties, cities, townships, school districts and special districts. Plus state agencies, DOTs, universities, utilities and federal buyers. But a large share of them publish bids through a **few dozen procurement platforms**, such as PlanetBids, QuestCDN, Bonfire, OpenGov Procurement, BidNet Direct, DemandStar, Periscope/BidSync, Bid Express, CivCast, and commercial plan rooms. One good connector for one platform covers thousands of agencies. Federal work comes from SAM.gov, which has an API.
- **The long tail is where AI earns its keep.** Thousands of small agencies post a "Bids & RFPs" page on their own website, often on CivicPlus or Granicus templates. Writing hand-built scrapers for each one doesn't scale. An LLM-driven generic extractor does: fetch the page, find the bid listings, pull out structured fields, and follow links to documents. It only runs when a page has actually changed.
- **The sales data falls out of the project data.** Many sources publish **plan holder lists** (who downloaded the documents), **bid tabulations** (who bid and at what price) and **awards**. State contractor license boards and Secretary of State business registries let us verify and normalize company identities. Paid enrichment providers (Apollo, Clay, People Data Labs, etc.) fill in contacts.

### What the research changed (see `docs/research/01-landscape.md`)

- **Build platform-first, not state-first.** Connectors for QuestCDN, PlanetBids, OpenGov, Bonfire, BidNet, DemandStar, CivCast, Bid Express/DOT sites, SAM.gov, CanadaBuys, SEAO and bids&tenders each work **nationally** once built. States only decide which long-tail agency sites we add to the registry first.
- **Source tiers:** (A) official open data/APIs (SAM.gov, CanadaBuys, SEAO, DOT bid tabs), (B) open listing pages, (C) free login as Ruh, (D) paid per-document or subscription, (E) partnership-only (builders exchanges, association plan rooms, QuestCDN, which bars aggregators from Premier). Every source in the registry carries its tier.
- **Documents cost money at scale.** Some platforms charge per download (QuestCDN example: $22/project), and ConstructConnect reportedly spends $3M+/yr on plan documents. We'll need a **document budget and fetch policy**, e.g. fetch documents only for projects matching Ruh users' trades and regions, and buy the rest on demand.
- **Private jobs mostly come from GC invites,** which sit behind BuildingConnected and PlanHub logins. Don't scrape those. Instead: (1) a **"forward your bid invites to Ruh" email inbox** that AI parses, which uses Ruh's existing GC/sub base; (2) builders-exchange and association partnerships; (3) permits and planning agendas as early signals.
- **Plan holder lists + bid tabs + state license data** (CA CSLB, FL DBPR, WA L&I, TX TDLR) give us the contractor database almost for free.

## 3. Architecture

```
            ┌────────────────────── Source Registry ──────────────────────┐
            │ every agency/site we know of: URL, platform type, state,     │
            │ jurisdiction, crawl schedule, health, legal/ToS flags        │
            └──────────────┬───────────────────────────────────────────────┘
                           │
 Discovery (find sources)  │   Scheduler (adaptive frequency)
 - gov directories, Census │        │
   gov list, search, LLM   ▼        ▼
 - platform agency lists  ┌───────────────────────────┐
                          │ Fetch workers             │  HTTP first, headless browser
                          │ (connectors per platform  │  only when needed; politeness,
                          │  + generic AI extractor)  │  per-domain rate limits, proxies
                          └─────────────┬─────────────┘
                                        ▼
                          Raw snapshot store (S3): HTML/JSON/PDF, content-hashed
                                        │  only changed content continues ▼
                          ┌───────────────────────────┐
                          │ Extraction & normalization│  deterministic parsers first,
                          │ (LLM for unstructured)    │  LLM for long tail / PDFs
                          └─────────────┬─────────────┘
                                        ▼
                          ┌───────────────────────────┐
                          │ Entity resolution         │  projects ↔ projects (dedup)
                          │                           │  companies ↔ companies
                          └──────┬──────────────┬─────┘
                                 ▼              ▼
                     Projects DB (canonical)   Contractors DB  ──► enrichment ──► sales lists / CRM
                     + change history/events   + bid history
                                 │
                                 ▼
                     Search index + API ──► Ruh platform (alerts, saved searches)
```

### Key design points

- **Source Registry is the heart of the system.** Each source has a type (platform connector vs. generic), a schedule, a health score and a last-change time. Covering a new state mostly means filling in its registry entries.
- **Adaptive freshness instead of brute force.** Polling 500k sources every hour is around 140 requests/second, which is doable. But it's smarter to poll often only where things change: projects within about two weeks of their bid date, sources with recent activity, and platforms with feeds or APIs. Quiet sources get checked daily or weekly. That gives "near real time" where it matters, typically minutes to an hour, at a fraction of the cost.
- **Change detection is content-hashed.** If a page or its document list hasn't changed, nothing downstream runs. A change emits an event (new project, addendum posted, bid date moved, Q&A/RFI answered, plan holder added, results posted). Those events feed both the Ruh UI and alerts.
- **A project's identity is separate from where we saw it.** One **canonical project** links to many **source listings**. Matching uses the agency plus the solicitation/bid number, then fuzzy title, location, bid date and scope, with embeddings as a tiebreaker and human review for low-confidence merges. The agency's own posting wins on conflicting fields.
- **We host documents.** We download and store plan sets, specs, addenda and bid forms ourselves (S3), versioned by addendum, because Ruh needs them for takeoff. Document sets are deduplicated by content hash, so the same plan set from two sources is stored once.
- **Use the LLM sparingly so it stays affordable.** Deterministic parsers handle the big platforms. The LLM runs only on new or changed long-tail content, uses a small, cheap model for extraction and classification, and uses a stronger model for occasional work: discovering sources and drafting new connectors. Per-source extraction recipes generated by the LLM can be cached and re-used until a page's layout changes.

## 4. Suggested tech stack

Chosen for scale, low operating cost and a small team. These will be adjusted to whatever Ruh already runs.

| Concern | Choice | Why |
|---|---|---|
| Language | **Python** for crawlers/extraction/ML; TypeScript if the API layer should match the Ruh frontend | Best scraping, PDF and AI ecosystem |
| Fetching | `httpx` (async) + **Playwright** only for JS-heavy sites | Headless browsers cost 10–50x more than plain HTTP |
| Orchestration | **Temporal** (or a simpler queue: SQS + workers to start) | Durable retries, schedules and long-running crawls across 100k+ sources |
| Primary DB | **PostgreSQL** (+ PostGIS for geography, pgvector for embeddings) | One reliable database handles tens of millions of rows; easy to staff |
| Raw/doc storage | **S3** (or equivalent) | Cheap and lets us re-parse history without re-crawling |
| Search | Postgres full-text to start → **OpenSearch/Typesense** when needed | Avoid a second system until volume demands it |
| AI | Claude **Haiku** for bulk extraction/classification; **Sonnet/Opus** for source discovery, connector generation, hard documents | Matches model cost to task difficulty |
| PDF/plans | `pymupdf` / OCR (e.g. Textract) for scanned specs | Spec books and bid forms are mostly PDFs |
| Enrichment | State license boards + SoS registries (free), then Apollo / Clay / PDL (paid) | Verify identity cheaply first, pay only for qualified leads |
| Infra | Containers on **AWS** (ECS/Fargate or k8s), IaC with Terraform | Workers scale with the crawl queue |
| Observability | Per-source health dashboard, freshness SLAs, extraction accuracy sampling | Knowing a source quietly broke is half the job |

## 5. Phased plan

**Phase 0 — Research (pilot state), ~2 weeks**
- Inventory every source in one pilot state: platforms, agency sites, DOT, counties, cities, school/special districts, plan rooms, and federal work in the state.
- For each, record the platform, access model (open, free login, paid), ToS terms, whether plan holder lists and bid results are published, and the update cadence.
- Rank platforms by coverage, so we know which ~10 connectors cover the most agencies.
- Deliverable: source inventory spreadsheet + coverage estimate + legal/ToS summary.

**Phase 1 — Pilot pipeline (one state)**
- Source registry, scheduler, fetchers, connectors for the top platforms, and the generic AI extractor for the long tail.
- Canonical project model, dedup, change/event tracking, a basic API.
- Success metric: we capture at least X% of the bids a commercial aggregator shows for that state, with Y-hour median freshness.

**Phase 2 — Contractor intelligence**
- Plan holders, bidders and awardees → company entity resolution → license/registry verification → contact enrichment → scored lead lists and CRM sync.

**Phase 3 — Ruh integration**
- Search, saved searches, alerts and "bid this job" in Ruh, plus matching projects to users by trade and geography.

**Phase 4 — Scale nationally**
- New states mostly mean registry entries. New connectors are only needed for regional platforms. Automated source discovery keeps finding new sources.

## 6. Risks to take seriously

_(Legal/ToS is owned by Jesse; listed here for engineering awareness only.)_

- **Terms of service and redistribution.** Many procurement platforms forbid scraping or redistribution, and plan sets are copyrighted by the design professionals. Public records are generally fair game, but *how* we get and show them matters.
- **Gated access.** Some documents require registration, and being an official plan holder can mean the agency sends us addenda and lists us as a prospective bidder. We should not register fake bidders.
- **Contact data compliance.** Cold email (CAN-SPAM), calling/texting cell phones (TCPA) and state privacy laws all apply to sales outreach.
- **Silent breakage.** Sites change layouts all the time. Health monitoring and auto-repair of extraction recipes are core features, not extras.

## 7. Decisions (from Jesse, 2026-12-10)

- **Documents:** host project details *and* documents ourselves, since they're needed for takeoff. Legal is handled by Jesse.
- **Access tiers:** split sources into **open** (no login) and **login-required**. Ruh registers as itself, as a company, never as a fake bidder. How login-required sources are handled (plan holder listings, per-download fees) is still to be designed.
- **Freshness target:** changes appear in our system **within 1 hour**.
- **Scope:** **all** construction jobs, public **and** private, that we can access.
- **Geography:** continental U.S. first, then Alaska and Hawaii, then **Canada** (for Ruh's Canadian clients).
- **Integration:** this system exposes an **API**; Ruh and the internal CRM pull from it. Ruh's stack doesn't constrain this one.
- **Sales scoring / lead priority:** deferred. **Get the data first**, then do curation and organization.
- **Speed:** build quickly. Favor managed services and simple choices over custom infrastructure.
- **Reference to study:** QuestCDN and other aggregators (research in `docs/research/`).
