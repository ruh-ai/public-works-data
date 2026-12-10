# Research 02: Pilot source access (WA / OR / CA): what works, what's blocked

Date: 2026-12-10. Method: hands-on probing of each platform's public pages and APIs with an honest bot User-Agent, at 1 request/second, with no logins.

## Summary

| Source | Status | Coverage (pilot states) | What we get | Notes |
|---|---|---|---|---|
| **CivicPlus `/Bids.aspx`** (city/county/district sites) | ✅ built | 197 sites found from 1,348 .gov domains (CA 104, WA 60, OR 31) | Bid list, details, dates, documents (public links) | Discovery = CISA .gov list + template fingerprint. Many sites use .org/.us/.com domains: discovery to expand. |
| **OpenGov Procurement** | ✅ built | 137 agencies (CA 120, WA 12, OR 5) | List, details, contacts, addenda, award, **plan holders** (when agency enables) | JSON API at `api.procurement.opengov.com/api/v1`. Document files come via ~20 h signed links; the UI requires login to download: **decision pending**, stored as metadata now. Plan-holder data contains EIN/DUNS: we never store those. |
| **Caltrans** (Contractor's Corner) | ✅ built | All advertised state highway work | Ads, **plan holders w/ contacts**, sub sign-ups, specs/addenda/forms (public), awards + low bid | ServiceNow page API. Plans need login + NDA (marked `requires_login`). Full bidder list not public right now. |
| **WSDOT** | ✅ built | All advertised + pending-award | Ads, est. value range, contact, **plans/specs/addenda (public)**, **plan holders**, apparent low/2nd/3rd + engineer's estimate | Public IIS directory at `ftp.wsdot.wa.gov/contracts/`. Monthly bid-tab PDFs (all bidders, item prices) not parsed yet. |
| **ODOT** | ✅ built | Lettings last 60 days + upcoming | Contract, name, county, bid date, bid-tab / award / NOI PDFs | SharePoint REST. Plan holders and plans only in eBIDS (free account → tier C, next). PBR PDF (all bidders) not parsed yet. |
| **SAM.gov** (federal) | ⏸ built, needs key | All federal construction in 3 states | Notices, awards | Needs a free API key from a Ruh SAM.gov account. |
| **WA L&I licenses** | ✅ loaded | 161,669 contractors | License, specialty, status, address, phone, principal, UBI | data.wa.gov `m8qx-ubtq` (also principals, bonds, insurance; **prevailing-wage intents/affidavits = who built what, incl. subs**: next). |
| **OR CCB licenses** | ✅ loaded | 45,852 licenses | Endorsements, bond/insurance, address, phone, RMI | data.oregon.gov `g77e-6bhs`. OR SOS business registry `tckn-sxa6` (1.6M) available for enrichment. |
| **CA CSLB licenses** | ⚠️ manual | ~700k (est.) | License master | CSLB's firewall rejects scripted downloads. Download the CSV by hand → `var/licenses/ca_cslb_master.csv` → `pworks load-licenses --state CA`. |
| **PlanetBids** | ⛔ blocked | ~80 CA agencies + Port of Portland, Portland Public Schools | — | Data API returns 403 to honest bot user-agents. Options: ask PlanetBids for access, VendorLine (paid), or skip. **Not worked around.** |
| **QuestCDN** | ⛔ by policy | ~18+ providers verified (national, Midwest-heavy) | (technically: details, plan holders, Q&A) | `robots.txt` disallows all crawlers; aggregators barred from Premier. Treat as partnership. |
| **Bonfire (Euna)** | ⛔ by policy | 36 agencies found (incomplete) | (technically: list only) | `robots.txt` disallows all crawlers; detail pages behind Cloudflare challenge; docs need vendor login. |
| Bid Express (bidx.com) | ⛔ login | DOT lettings | — | Everything redirects to login; DOTs republish what we need. |

Blocked platforms are kept in `data/sources/blocked_platforms.csv` as tier E (auto-disabled) so coverage gaps stay visible.

## Decisions needed (Jesse)
1. PlanetBids: request access / pay for VendorLine / skip.
2. QuestCDN and Bonfire: confirm "partnership only" (robots.txt says no).
3. OpenGov documents: download through the public API's signed links, or keep metadata + portal link only.
4. Free Ruh accounts (tier C) to unlock: ODOT eBIDS (plans + plan holders), PlanetBids agencies (if allowed), SAM.gov API key.

## Next free sources to add
- WA prevailing-wage Intents/Affidavits (1.3M rows): every public works prime **and subcontractor** in WA, with the awarding agency. Huge for the contractor database.
- WSDOT monthly bid-tab PDFs + ODOT PBR PDFs → full bidder lists with amounts.
- CivicPlus discovery beyond `.gov` domains (Census government list → website URLs), plus other website templates (Granicus, Revize).
- State portals: WA WEBS, OregonBuys, Cal eProcure.
