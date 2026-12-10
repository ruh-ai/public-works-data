-- Public works data, first cut. Everything lives in its own schema so nothing else in the database is touched.
-- Safe to run again: every statement is "if not exists".
-- Names follow docs/PLAN.md section 7 (agency, source, listing); more tables come later.

create schema if not exists public_works;
revoke all on schema public_works from public;

-- One row per government (city, town, county). Built from Wikidata by scripts/build_agencies.py.
create table if not exists public_works.agency (
  wikidata_id  text primary key,
  name         text not null,
  kind         text,            -- city | town | county | city-county
  state        text,            -- postal code
  population   integer,
  website      text,
  groups       text[],          -- big100k, pilot_WA, pilot_OR, pilot_ID, pilot_CA
  builder      text,            -- website builder spotted: civicplus, granicus, ...
  platforms    text[],          -- bid platforms the agency's own site links to (noted only, never fetched)
  bid_pages    text[],          -- the agency's own bid / RFP pages
  scan_status  text,            -- ok | unreachable | http_403 | blocked_by_robots | no_website
  scanned_at   timestamptz,
  updated_at   timestamptz not null default now()
);

-- One row per place we read from. For now: RSS/Atom feeds on agency websites.
create table if not exists public_works.source (
  url          text primary key,
  agency_id    text references public_works.agency(wikidata_id),
  kind         text not null default 'rss',
  title        text,
  is_bids      boolean not null default false,  -- false = a feed on the site that isn't about bids (news, agendas)
  tier         text not null default 'B',       -- PLAN.md tiers; agency RSS is public, no login
  enabled      boolean not null default true,
  last_checked_at timestamptz,
  last_entries integer,
  last_error   text,
  first_seen   timestamptz not null default now()
);

-- One row per bid notice as one source states it. Re-reading a feed updates the row; it never duplicates it.
create table if not exists public_works.listing (
  id           bigserial primary key,
  feed_url     text not null references public_works.source(url),
  external_id  text not null,
  title        text,
  url          text,
  summary      text,
  published_at timestamptz,
  first_seen   timestamptz not null default now(),
  last_seen    timestamptz not null default now(),
  unique (feed_url, external_id)
);

create index if not exists listing_published_idx on public_works.listing (published_at desc);
create index if not exists source_agency_idx on public_works.source (agency_id);

-- Easy reading: bids with their agency.
create or replace view public_works.bid_listing as
select l.published_at, a.state, a.name as agency, l.title, l.url, l.summary, l.first_seen, l.last_seen
from public_works.listing l
join public_works.source s on s.url = l.feed_url and s.is_bids
left join public_works.agency a on a.wikidata_id = s.agency_id;
