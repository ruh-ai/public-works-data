-- Core schema for the public works data pipeline. See docs/PLAN.md section 7.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- Who is buying: cities, counties, districts, state agencies, federal, private owners.
CREATE TABLE agency (
  id          bigserial PRIMARY KEY,
  name        text NOT NULL,
  norm_name   text NOT NULL,
  kind        text,                 -- city/county/district/state/federal/private/unknown
  state       text,
  website     text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (norm_name, state)
);

-- Every place we pull from. Seeded from data/sources/*.csv.
CREATE TABLE source (
  id               bigserial PRIMARY KEY,
  key              text NOT NULL UNIQUE,      -- stable id, e.g. "opengov:seattle"
  platform         text NOT NULL,             -- connector name
  name             text NOT NULL,
  url              text NOT NULL,
  state            text,
  agency_id        bigint REFERENCES agency(id),
  tier             char(1) NOT NULL DEFAULT 'B',  -- A open data, B public pages, C free login, D paid, E partnership
  priority         int NOT NULL DEFAULT 50,   -- higher wins when sources disagree (agency's own portal = high)
  config           jsonb NOT NULL DEFAULT '{}',
  enabled          boolean NOT NULL DEFAULT true,
  interval_minutes int NOT NULL DEFAULT 60,
  next_check_at    timestamptz NOT NULL DEFAULT now(),
  last_check_at    timestamptz,
  last_success_at  timestamptz,
  last_changed_at  timestamptz,
  last_hash        text,
  last_error       text,
  consecutive_failures int NOT NULL DEFAULT 0,
  last_listing_count int,
  locked_until     timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX source_due ON source (next_check_at) WHERE enabled;

-- One log row per crawl attempt.
CREATE TABLE crawl_run (
  id          bigserial PRIMARY KEY,
  source_id   bigint NOT NULL REFERENCES source(id) ON DELETE CASCADE,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  ok          boolean,
  requests    int DEFAULT 0,
  listings    int DEFAULT 0,
  new_listings int DEFAULT 0,
  changed_listings int DEFAULT 0,
  events      int DEFAULT 0,
  error       text
);

-- Raw fetched content, stored on disk by content hash.
CREATE TABLE snapshot (
  id           bigserial PRIMARY KEY,
  source_id    bigint REFERENCES source(id) ON DELETE CASCADE,
  url          text NOT NULL,
  fetched_at   timestamptz NOT NULL DEFAULT now(),
  http_status  int,
  content_hash text,
  bytes        int,
  storage_key  text
);
CREATE INDEX snapshot_source ON snapshot (source_id, fetched_at DESC);

-- The real-world job, deduplicated across sources.
CREATE TABLE project (
  id              bigserial PRIMARY KEY,
  title           text NOT NULL,
  norm_title      text NOT NULL,
  agency_id       bigint REFERENCES agency(id),
  agency_name     text,
  solicitation_no text,
  norm_solicitation text,
  description     text,
  status          text NOT NULL DEFAULT 'open',  -- open/closed/awarded/cancelled/unknown
  bid_due_at      timestamptz,
  posted_at       timestamptz,
  prebid_at       timestamptz,
  state           text,
  county          text,
  city            text,
  est_value       numeric,
  category        text,
  is_construction boolean,
  trades          text[] NOT NULL DEFAULT '{}',
  is_public       boolean NOT NULL DEFAULT true,
  contact         jsonb,
  primary_listing_id bigint,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX project_title_trgm ON project USING gin (norm_title gin_trgm_ops);
CREATE INDEX project_solicitation ON project (norm_solicitation);
CREATE INDEX project_due ON project (bid_due_at);
CREATE INDEX project_state ON project (state);

-- What one source says about one job.
CREATE TABLE listing (
  id            bigserial PRIMARY KEY,
  source_id     bigint NOT NULL REFERENCES source(id) ON DELETE CASCADE,
  external_id   text NOT NULL,
  project_id    bigint REFERENCES project(id) ON DELETE SET NULL,
  match_method  text,
  match_score   real,
  url           text,
  title         text,
  data          jsonb NOT NULL,       -- normalized fields
  raw           jsonb,                -- source-specific payload
  content_hash  text NOT NULL,
  detail_fetched_at timestamptz,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at  timestamptz NOT NULL DEFAULT now(),
  removed_at    timestamptz,
  UNIQUE (source_id, external_id)
);
CREATE INDEX listing_project ON listing (project_id);

ALTER TABLE project ADD CONSTRAINT project_primary_listing_fk
  FOREIGN KEY (primary_listing_id) REFERENCES listing(id) ON DELETE SET NULL;

-- Files: plans, specs, addenda, bid forms, results. Content stored once by hash.
CREATE TABLE document (
  id            bigserial PRIMARY KEY,
  project_id    bigint NOT NULL REFERENCES project(id) ON DELETE CASCADE,
  listing_id    bigint REFERENCES listing(id) ON DELETE SET NULL,
  url           text NOT NULL,
  filename      text,
  kind          text,                 -- plans/specs/addendum/bid_form/results/qa/document
  addendum_no   int,
  size_bytes    bigint,
  posted_at     timestamptz,
  requires_login boolean NOT NULL DEFAULT false,
  content_hash  text,
  storage_key   text,
  text_chars    int,
  fetched_at    timestamptz,
  fetch_error   text,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, url)
);

-- Everything that changes becomes an event, so Ruh can sync incrementally.
CREATE TABLE event (
  id          bigserial PRIMARY KEY,
  project_id  bigint REFERENCES project(id) ON DELETE CASCADE,
  listing_id  bigint REFERENCES listing(id) ON DELETE SET NULL,
  source_id   bigint REFERENCES source(id) ON DELETE SET NULL,
  type        text NOT NULL,   -- project_created, listing_added, bid_date_changed, document_added, addendum_posted,
                               -- status_changed, plan_holder_added, results_posted, awarded, field_changed, listing_removed
  payload     jsonb NOT NULL DEFAULT '{}',
  detected_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX event_detected ON event (detected_at DESC);
CREATE INDEX event_project ON event (project_id);

-- Contractors, suppliers, consultants: anyone who shows up on a job.
CREATE TABLE company (
  id          bigserial PRIMARY KEY,
  name        text NOT NULL,
  norm_name   text NOT NULL,
  address     text,
  city        text,
  state       text,
  zip         text,
  phone       text,
  email       text,
  website     text,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX company_norm_trgm ON company USING gin (norm_name gin_trgm_ops);
CREATE INDEX company_norm ON company (norm_name, state);

CREATE TABLE company_contact (
  id          bigserial PRIMARY KEY,
  company_id  bigint NOT NULL REFERENCES company(id) ON DELETE CASCADE,
  name        text,
  title       text,
  email       text,
  phone       text,
  source_id   bigint REFERENCES source(id) ON DELETE SET NULL,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (company_id, name, email, phone)
);

-- State license records (CSLB, WA L&I, OR CCB). Loaded in bulk; linked to company when matched.
CREATE TABLE license (
  id              bigserial PRIMARY KEY,
  state           text NOT NULL,
  board           text NOT NULL,
  license_no      text NOT NULL,
  business_name   text NOT NULL,
  norm_name       text NOT NULL,
  dba             text,
  classifications text[] NOT NULL DEFAULT '{}',
  status          text,
  issued_on       date,
  expires_on      date,
  address         text,
  city            text,
  zip             text,
  phone           text,
  business_type   text,
  data            jsonb,
  company_id      bigint REFERENCES company(id) ON DELETE SET NULL,
  updated_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (state, board, license_no)
);
CREATE INDEX license_norm_trgm ON license USING gin (norm_name gin_trgm_ops);
CREATE INDEX license_norm ON license (norm_name, state);
CREATE INDEX license_phone ON license (phone);

-- A company's role on a project: plan holder, bidder, awardee, subcontractor.
CREATE TABLE participant (
  id          bigserial PRIMARY KEY,
  project_id  bigint NOT NULL REFERENCES project(id) ON DELETE CASCADE,
  company_id  bigint NOT NULL REFERENCES company(id) ON DELETE CASCADE,
  role        text NOT NULL,
  bid_amount  numeric,
  rank        int,
  contact_name text,
  source_id   bigint REFERENCES source(id) ON DELETE SET NULL,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, company_id, role)
);
CREATE INDEX participant_company ON participant (company_id);

CREATE TABLE IF NOT EXISTS schema_migration (
  name       text PRIMARY KEY,
  applied_at timestamptz NOT NULL DEFAULT now()
);
