"""End-to-end pipeline test with fake connectors: dedup, change events, documents, participants."""
import os
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("PWORKS_DATABASE_URL", "postgresql://pw:pw@localhost:5432/pworks_test")

from pworks import crawler, db  # noqa: E402
from pworks.connectors.base import Connector, register  # noqa: E402
from pworks.model import DocRef, Listing, Party  # noqa: E402

DUE = datetime.now(timezone.utc) + timedelta(days=10)
STATE = {"due": DUE, "docs": 1, "holders": ["Acme Paving Inc"], "bidders": []}


@register
class FakeAgency(Connector):
    platform = "fake_agency"

    def list(self, http):
        yield Listing(external_id="A-1", title="2026 Citywide Asphalt Overlay Project", agency_name="City of Testville",
                      solicitation_no="PW 2026-01", bid_due_at=STATE["due"], state="WA", url="https://example.gov/a1")
        yield Listing(external_id="A-2", title="Janitorial Services for City Hall", agency_name="City of Testville",
                      bid_due_at=DUE, state="WA")

    def detail(self, http, lst):
        lst.detail_loaded = True
        if lst.external_id != "A-1":
            return lst
        lst.documents = [DocRef(url=f"https://example.gov/a1/doc{i}.pdf", filename=f"doc{i}.pdf",
                                kind="addendum" if i > 0 else "plans", addendum_no=i or None) for i in range(STATE["docs"])]
        lst.participants = [Party(company_name=n, role="plan_holder", phone="(360) 555-0100", state="WA") for n in STATE["holders"]]
        lst.participants += [Party(company_name=n, role="bidder", bid_amount=a, rank=i + 1) for i, (n, a) in enumerate(STATE["bidders"])]
        lst.detail_loaded = True
        return lst


@register
class FakeAggregator(Connector):
    platform = "fake_aggregator"

    def list(self, http):
        # same job, posted elsewhere with slightly different title/number formatting
        yield Listing(external_id="Q-99", title="Citywide Asphalt Overlay Project 2026", agency_name="Testville, City of",
                      solicitation_no="PW-2026-01", bid_due_at=STATE["due"], state="WA")


@pytest.fixture(scope="module", autouse=True)
def fresh_db():
    db.reset()
    db.migrate()
    with db.connect() as c:
        c.execute("""INSERT INTO source (key, platform, name, url, state, priority) VALUES
            ('fake:agency','fake_agency','Testville portal','https://example.gov','WA',90),
            ('fake:agg','fake_aggregator','Some aggregator','https://agg.example','WA',30)""")
    yield


def crawl(key):
    return crawler.run_once(keys=[key], force=True)[0]


def q(sql, *p):
    with db.connect() as c:
        return c.execute(sql, p).fetchall()


def test_first_crawl_creates_projects():
    r = crawl("fake:agency")
    assert r["ok"], r
    assert r["new"] == 2
    rows = q("SELECT title, is_construction, trades FROM project ORDER BY id")
    assert rows[0]["is_construction"] is True and "paving" in rows[0]["trades"]
    assert rows[1]["is_construction"] is False


def test_cross_source_dedup():
    r = crawl("fake:agg")
    assert r["ok"], r
    assert q("SELECT count(*) n FROM project")[0]["n"] == 2
    l = q("SELECT match_method FROM listing WHERE external_id='Q-99'")[0]
    assert l["match_method"] == "solicitation_no"
    # agency portal (priority 90) wins the title
    assert q("SELECT title FROM project WHERE norm_solicitation='PW202601'")[0]["title"].startswith("2026 Citywide")


def test_changes_emit_events():
    STATE["due"] = DUE + timedelta(days=7)
    STATE["docs"] = 2
    STATE["holders"] = ["Acme Paving Inc", "Bravo Construction LLC"]
    STATE["bidders"] = [("Acme Paving, Inc.", 1_250_000.0), ("Bravo Construction LLC", 1_310_000.0)]
    r = crawl("fake:agency")
    assert r["ok"], r
    types = {e["type"] for e in q("SELECT type FROM event")}
    assert {"bid_date_changed", "addendum_posted", "plan_holder_added", "results_posted"} <= types
    # "Acme Paving Inc" and "Acme Paving, Inc." are one company
    assert q("SELECT count(*) n FROM company WHERE norm_name = 'acme paving'")[0]["n"] == 1
    bids = q("SELECT c.name, x.bid_amount, x.rank FROM participant x JOIN company c ON c.id=x.company_id WHERE role='bidder' ORDER BY rank")
    assert [b["rank"] for b in bids] == [1, 2]


def test_no_change_no_events():
    before = q("SELECT count(*) n FROM event")[0]["n"]
    crawl("fake:agency")
    crawl("fake:agg")
    assert q("SELECT count(*) n FROM event")[0]["n"] == before


def test_api_smoke():
    from fastapi.testclient import TestClient
    from pworks.api import app
    c = TestClient(app)
    assert c.get("/api/stats").json()["projects"] == 2
    ps = c.get("/api/projects").json()
    assert len(ps) == 1 and ps[0]["sources"] == 2
    assert c.get(f"/projects/{ps[0]['id']}").status_code == 200
    assert c.get("/").status_code == 200 and c.get("/companies").status_code == 200
    assert c.get("/sources").status_code == 200 and c.get("/events").status_code == 200
    assert len(c.get("/api/events?since_id=0").json()) > 0
