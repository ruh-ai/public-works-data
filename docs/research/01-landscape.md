# Research 01: The bid-data landscape (US + Canada)

Date: 2026-12-10. Method: web search. Direct page fetches to vendor sites were blocked by this environment's network policy, so findings come from search results and the pages they cite. Vendor figures are marketing claims; **[unverified]** marks single-source or inferred items.

---

## 1. How big is the universe?

### United States: 2022 Census of Governments
| Type | Count |
|---|---|
| Counties | 3,031 |
| Municipalities | 19,491 |
| Townships | 16,214 |
| Independent school districts | 12,546 |
| Special districts | 39,555 |
| **Local governments total** | **90,837** (91,438 in the 2025 update) |

Sources: [Census 2022 CoG](https://census.gov/library/stories/2023/08/2022-census-of-governments.html), [Gov Org Summary](https://www.census.gov/library/publications/2026/econ/govtorg2225.html).

**Which ones procure construction:**
- Nearly all counties and cities do, and so do school districts.
- Among special districts, the buyers are water/sewer, transit, port, airport, housing, fire, park, hospital and utility districts. About 41% of special districts are natural-resource districts with little construction.
- **[unverified estimate]** Roughly **25–35k entities post a formal construction bid in a given year.**

**Other public buyers:**
- 50 state DOTs, plus state facilities and general services agencies
- universities
- about 2,700–3,800 housing authorities (HUD)
- about 3,300 NPIAS airports
- 2,000+ transit agencies (NTD)
- public utilities
- tribes
- federal buyers on SAM.gov, including USACE

**Benchmark:** Periscope's LinksPlus says it scans about **90,000 agency sites**, which is a good upper bound for public sources.

### Canada
- About 3,500+ municipalities
- 10 provinces and 3 territories
- About 400 school boards
- Provincial Crown corporations such as Hydro-Québec, BC Hydro, Metrolinx and Infrastructure Ontario

## 2. Where bids actually get posted (the platforms)

Most agencies don't host their own bid system. They use one of a few dozen platforms, so **one connector per platform covers hundreds to thousands of agencies.**

| Platform | Coverage (claimed) | Listing public? | Docs without login? | Plan holders visible? | Bid results? | Technical surface |
|---|---|---|---|---|---|---|
| **QuestCDN** | Thousands of owners and engineers, Midwest-heavy, national | Yes, per-provider list pages | Free preview where allowed; **download paid per project** (e.g. $22) | Yes, full contacts (likely login) | Yes, "Results" page | Server-rendered HTML, `qcpi.questcdn.com/cdn/posting/?group=&provider=`; no API |
| **PlanetBids** | 550+ agencies, CA-heavy | Yes, per agency | Free registration per agency | Prospective bidders list (registered) | Varies | JS SPA, `vendors.planetbids.com/portal/<id>/bo/bo-search` |
| **Bid Express / BidX** | Most state DOTs + 300+ locals | Free login | No | Paid tier | Agency's choice | No API; DOT sites often publish the same data openly |
| **CivCast** | TX-heavy, engineers | Yes | Free with account | **Public, with contacts** [unverified] | Automated bid tabs | JS app |
| **BidNet Direct** (SOVRA) | 1,100+ agencies (7,000+ "partnerships") | Abstracts | Free login | Varies | Varies | — |
| **Periscope S2G** (SOVRA) | 1,000+ orgs | Free account | Free account | ? | ? | — |
| **DemandStar** | 1,400+ agencies (FL, WA, MN) | Yes | Per-download outside free agency | Yes, "Planholders" link | Some | — |
| **Bonfire / Euna** | ~3,000 agencies US + CA | Yes, `<agency>.bonfirehub.com` | Free login | Generally no | Sometimes | Unofficial per-agency JSON endpoint [unverified] |
| **OpenGov Procurement** | Fast-growing (Phoenix, Seattle, Tampa…) | Yes | **Often yes** | Yes, "Followers" tab | Some | `procurement.opengov.com/portal/<slug>`, SPA with JSON behind it [unverified] |
| **bids&tenders** (CA) | Hundreds of ON/Atlantic municipalities | Yes | Paid supplier plan | **Yes before close** | **Yes, summary + award after close** | `<agency>.bidsandtenders.ca/...` |
| **CanadaBuys** (CA federal) | All federal | Yes | Yes | No | Award notices | **Official open-data CSV, refreshed daily or faster** |
| **SEAO** (Quebec) | Province + municipalities + education + health | Yes | — | — | Awards | **Open data, OCDS JSON** |
| **SAM.gov** (US federal) | All federal incl. USACE | Yes | USACE docs via PIEE (registration) | No | Award notices | **Official API** (`api.sam.gov/opportunities/v2/search`, free key); NAICS 23 / PSC Y,Z |
| Builders exchanges / plan rooms (BXWA, MBEX, SRBX, VBX, ARC) | Regional, **include private jobs** | Varies | Members (BXWA free to contractors) | Usually to members | Rarely | Varies |

Other platforms: Texas ESBD, Cal eProcure, MA DCAMM, BC Bid (Ivalua), Alberta Purchasing Connection, Ontario Tenders Portal (Jaggaer), MERX, Biddingo.

**The long tail:**
- Many small agencies post on their own websites. A large share run on **CivicPlus**, which has a standard `/Bids.aspx` page (possible RSS at `/RSSFeed.aspx?ModID=76` [unverified]), or on Granicus, Revize or similar templates.
- These templates can be fingerprinted, and an AI extractor can handle the rest.

## 3. How the incumbents do it

| Company | How they source | Scale (claimed) | Price |
|---|---|---|---|
| **Dodge** | 400+ field reporters + automated monitoring; **registers as a plan holder** on agency lists to pull docs; association partnerships in Canada | 636k US projects/yr | ~$5–15k/seat/yr [unverified] |
| **ConstructConnect** (iSqFt, BidClerk, CMD, Construction Journal) | Research team calls owners/architects/plan rooms; monitors 37k+ sources; **spends $3M+/yr buying plan documents**; GC network for private invites | 825k–1.4M active projects | $129–199/mo, Premium ~$10k+/yr |
| **BuildingConnected** (Autodesk) | Pure GC-submitted invites (4M+/mo); subs forward emailed invites in | 1M+ users | Free subs; Bid Board Pro ~$3.6k/yr |
| **PlanHub** | Free for GCs to post → subs/suppliers pay | 60k projects/yr | $2–4.4k/yr |
| **Deltek GovWin** (Onvia) | 150+ analysts; 100k+ SLED gov'ts | — | ~$29k/yr avg |
| **GovSpend** | **Tens of thousands of public-records requests/month** for POs/awards; meeting transcription | — | — |
| **BidNet/Periscope/MERX** (SOVRA) | Give e-procurement software free to agencies → first-party data | 7,000+ agencies | Vendor-paid |
| **QuestCDN** (owned by Hubexo/BuildCentral) | Agencies and engineers post directly; partner listings | — | **Explicitly bars aggregators/plan rooms from Premier membership** |
| AI entrants: ConstructionBids.ai, Cascade, Shovels.ai, BidPrime | Crawlers + LLMs; permits; bond/capital plans | 12.5k sources (ConstructionBids, rated 2.5/5); Shovels 130M permits, 2.3M contractor profiles | $59–99/mo |

**The common playbook:**
1. Crawl agency portals.
2. Register as a plan holder to get documents, addenda and plan holder lists.
3. Have humans verify.
4. Give away a workflow tool to one side of the market (free for agencies, or free for GCs) to create first-party data, and charge the other side.

## 4. Private jobs: where they really come from

1. **GC invites to bid** (largest channel): BuildingConnected, PlanHub, Blue Book, and email. These sit behind logins and terms of service, so **don't scrape them.**
2. **Builders exchanges and association plan rooms** (BXWA, MBEX, SRBX, VBX; in Canada BCCA BidCentral, LINK2BUILD, Buildworks, ACQ). They are membership-based, and partnerships are the norm. Dodge and ConstructConnect both partnered with them.
3. **Reporters calling** architects, owners and reprographers. AI outreach can now do this; Dodge is hiring for exactly that.
4. **Pre-bid signals:** building permits (city open-data portals, Shovels), planning and zoning agendas, and bond and capital plans.

**➜ Ruh's structural advantage:** Ruh already has GCs and subs on the platform. A "forward your invites to Ruh" inbox, plus GC-side posting inside Ruh, is the same mechanism that made BuildingConnected and PlanHub work. No scraping is needed for that channel.

## 5. Contractor / bidder data (for sales)

| Source | What it gives | Access |
|---|---|---|
| Plan holder lists | Company, contact, email, phone, certifications | QuestCDN, CivCast, OpenGov Followers, DemandStar, bids&tenders, BXWA, DOT sites |
| Bid tabulations / results | Who bid, at what price | DOT sites (**TxDOT has a downloadable dashboard**, Caltrans bid summaries), QuestCDN Results, bids&tenders, agency PDFs, council agendas |
| **CA CSLB** | 700k+ licenses | Free master list download; full file $235 |
| **FL DBPR** | Certified/registered contractors | Free, weekly |
| **TX TDLR** | Trade licenses (TX has no GC license) | Free, daily CSV |
| **WA L&I** | Contractors, principals, bonds, insurance; **prevailing-wage intents/affidavits = statewide award + sub signal** | Free open data |
| CA DIR | Public works contractor registration ↔ projects | Search tool; bulk TBD |
| Secretary of State registries | Business entities | FL Sunbiz free daily; others paid ($500–$9.5k) |
| SAM.gov entities, USAspending | Federal contractors and awards | Free API |
| CanadaBuys / SEAO awards | Canadian awards | Free open data |

## 6. Pilot recommendation (from research)

1. **Washington:** Cleanest open data. L&I contractor data plus prevailing-wage intents link awards to subcontractors. BXWA is free to contractors. WSDOT lettings are public. Best for proving the whole pipeline end to end, fast.
2. **California:** Largest volume. Free CSLB data plus DIR registration. Concentrated on PlanetBids, OpenGov/Bonfire, BidNet and Caltrans.
3. **Florida:** Free DBPR and Sunbiz data, FDOT on Bid Express, strong public-records law, DemandStar density.
4. Texas is the second wave: largest volume but fragmented, with no GC license. Quebec is the Canada pilot because of SEAO open data.
