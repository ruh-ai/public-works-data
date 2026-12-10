"""Turn connector listings into canonical projects, documents, participants and change events."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from .db import J
from .model import DocRef, Listing, Party
from .normalize import classify, norm_company, norm_phone, norm_solicitation, norm_text

# Fields whose change is worth an event of its own.
TRACKED = {
    "bid_due_at": "bid_date_changed",
    "status": "status_changed",
    "prebid_at": "field_changed",
    "title": "field_changed",
    "est_value": "field_changed",
    "description": "field_changed",
    "qa_count": "qa_updated",
}
PROJECT_FIELDS = [
    "title", "agency_name", "solicitation_no", "description", "status", "bid_due_at", "posted_at", "prebid_at",
    "state", "county", "city", "est_value", "category", "contact",
]


def listing_hash(data: dict) -> str:
    d = dict(data)
    d["documents"] = sorted(d.get("documents") or [], key=lambda x: x.get("url") or "")
    d["participants"] = sorted(d.get("participants") or [], key=lambda x: (x.get("role") or "", x.get("company_name") or ""))
    return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()


class Stats:
    def __init__(self):
        self.listings = self.new = self.changed = self.events = 0


def add_event(conn, stats: Stats | None, type_: str, project_id, listing_id, source_id, payload: dict | None = None):
    conn.execute(
        "INSERT INTO event (project_id, listing_id, source_id, type, payload) VALUES (%s,%s,%s,%s,%s)",
        (project_id, listing_id, source_id, type_, J(payload or {})),
    )
    if stats:
        stats.events += 1


# --- agencies ---------------------------------------------------------------------------------
def upsert_agency(conn, name: str | None, state: str | None, kind: str | None = None) -> int | None:
    if not name:
        return None
    n = norm_text(name)
    row = conn.execute(
        """INSERT INTO agency (name, norm_name, state, kind) VALUES (%s,%s,%s,%s)
           ON CONFLICT (norm_name, state) DO UPDATE SET name = agency.name RETURNING id""",
        (name.strip(), n, state, kind),
    ).fetchone()
    return row["id"]


# --- dedup ------------------------------------------------------------------------------------
def resolve_project(conn, source: dict, data: dict) -> tuple[int | None, str | None, float | None]:
    """Find an existing project this listing describes (posted on another source), or None."""
    state = data.get("state")
    nsol = norm_solicitation(data.get("solicitation_no"))
    ntitle = norm_text(data.get("title"))
    due = data.get("bid_due_at")
    agency = norm_text(data.get("agency_name"))
    exclude_same_source = """NOT EXISTS (SELECT 1 FROM listing l WHERE l.project_id = p.id AND l.source_id = %(src)s)"""
    params = {"src": source["id"], "state": state, "nsol": nsol, "ntitle": ntitle, "due": due, "agency": agency}

    if len(nsol) >= 4:
        row = conn.execute(
            f"""SELECT p.id, similarity(coalesce(lower(p.agency_name),''), %(agency)s::text) AS asim,
                       similarity(p.norm_title, %(ntitle)s::text) AS tsim
                FROM project p
                WHERE p.norm_solicitation = %(nsol)s::text AND (p.state = %(state)s::text OR p.state IS NULL OR %(state)s::text IS NULL)
                  AND {exclude_same_source}
                ORDER BY asim DESC, tsim DESC LIMIT 1""",
            params,
        ).fetchone()
        if row and (row["asim"] >= 0.3 or row["tsim"] >= 0.4):
            return row["id"], "solicitation_no", 1.0

    if len(ntitle) >= 12:
        rows = conn.execute(
            f"""SELECT p.id, p.bid_due_at, similarity(p.norm_title, %(ntitle)s::text) AS tsim,
                       similarity(coalesce(lower(p.agency_name),''), %(agency)s::text) AS asim
                FROM project p
                WHERE p.norm_title %% %(ntitle)s::text
                  AND (p.state = %(state)s::text OR p.state IS NULL OR %(state)s::text IS NULL)
                  AND {exclude_same_source}
                ORDER BY tsim DESC LIMIT 5""",
            params,
        ).fetchall()
        for r in rows:
            same_day = bool(due and r["bid_due_at"] and abs((r["bid_due_at"] - _dt(due)).total_seconds()) < 36 * 3600)
            if r["tsim"] >= 0.55 and same_day:
                return r["id"], "title+date", float(r["tsim"])
            if r["tsim"] >= 0.85 and r["asim"] >= 0.5 and (not due or not r["bid_due_at"] or same_day):
                return r["id"], "title+agency", float(r["tsim"])
    return None, None, None


def _dt(v):
    if isinstance(v, datetime):
        return v
    return datetime.fromisoformat(v)


def create_project(conn, data: dict, agency_id: int | None) -> int:
    is_c, trades = classify(data.get("title"), data.get("description"), data.get("category"))
    if data.get("is_construction") is not None:
        is_c = data["is_construction"]
    row = conn.execute(
        """INSERT INTO project (title, norm_title, agency_id, agency_name, solicitation_no, norm_solicitation, description,
               status, bid_due_at, posted_at, prebid_at, state, county, city, est_value, category, is_construction, trades,
               is_public, contact)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            data["title"], norm_text(data["title"]), agency_id, data.get("agency_name"), data.get("solicitation_no"),
            norm_solicitation(data.get("solicitation_no")) or None, data.get("description"), derive_status(data),
            data.get("bid_due_at"), data.get("posted_at"), data.get("prebid_at"), data.get("state"), data.get("county"),
            data.get("city"), data.get("est_value"), data.get("category"), is_c, trades, data.get("is_public", True),
            J(data.get("contact")) if data.get("contact") else None,
        ),
    ).fetchone()
    return row["id"]


def derive_status(data: dict) -> str:
    s = (data.get("status") or "").lower()
    due = data.get("bid_due_at")
    if s == "open" and due and _dt(due) < datetime.now(timezone.utc) - timedelta(days=1):
        return "closed"  # sources often leave expired bids marked open
    if s in ("open", "closed", "awarded", "cancelled"):
        return s
    if due:
        return "closed" if _dt(due) < datetime.now(timezone.utc) else "open"
    return s or "open"


def refresh_project(conn, project_id: int) -> None:
    """Recompute canonical fields from all listings: highest-priority source wins, gaps filled by others."""
    rows = conn.execute(
        """SELECT l.id, l.data, s.priority FROM listing l JOIN source s ON s.id = l.source_id
           WHERE l.project_id = %s ORDER BY s.priority DESC, l.first_seen_at ASC""",
        (project_id,),
    ).fetchall()
    if not rows:
        return
    merged: dict = {}
    for r in rows:
        for f in PROJECT_FIELDS:
            v = r["data"].get(f)
            if merged.get(f) in (None, "", []) and v not in (None, "", []):
                merged[f] = v
    is_c, trades = classify(merged.get("title"), merged.get("description"), merged.get("category"))
    explicit = [r["data"].get("is_construction") for r in rows if r["data"].get("is_construction") is not None]
    if explicit:
        is_c = any(explicit)
    conn.execute(
        """UPDATE project SET title=%s, norm_title=%s, agency_name=%s, solicitation_no=%s, norm_solicitation=%s,
               description=%s, status=%s, bid_due_at=%s, posted_at=%s, prebid_at=%s, state=%s, county=%s, city=%s,
               est_value=%s, category=%s, contact=%s, is_construction=%s, trades=%s, primary_listing_id=%s, updated_at=now()
           WHERE id=%s""",
        (
            merged.get("title") or "(untitled)", norm_text(merged.get("title")), merged.get("agency_name"),
            merged.get("solicitation_no"), norm_solicitation(merged.get("solicitation_no")) or None,
            merged.get("description"), derive_status(merged), merged.get("bid_due_at"), merged.get("posted_at"),
            merged.get("prebid_at"), merged.get("state"), merged.get("county"), merged.get("city"),
            merged.get("est_value"), merged.get("category"), J(merged["contact"]) if merged.get("contact") else None,
            is_c, trades, rows[0]["id"], project_id,
        ),
    )


# --- companies --------------------------------------------------------------------------------
def upsert_company(conn, p: Party, source_id: int | None) -> int | None:
    name = (p.company_name or "").strip()
    n = norm_company(name)
    if len(n) < 2:
        return None
    phone = norm_phone(p.phone)
    state = (p.state or "").upper()[:2] or None
    row = conn.execute(
        "SELECT id FROM company WHERE norm_name = %s AND (state = %s::text OR state IS NULL OR %s::text IS NULL) LIMIT 1",
        (n, state, state),
    ).fetchone()
    if not row and phone:
        # same phone + reasonably similar name (a shared phone alone can be a plan room or a parent company)
        row = conn.execute(
            "SELECT id FROM company WHERE phone = %s AND similarity(norm_name, %s::text) >= 0.5 LIMIT 1", (phone, n)
        ).fetchone()
    if not row:
        row = conn.execute(
            """SELECT id FROM company WHERE norm_name %% %s::text AND similarity(norm_name, %s::text) >= 0.9
               AND (state = %s::text OR state IS NULL OR %s::text IS NULL) ORDER BY similarity(norm_name, %s::text) DESC LIMIT 1""",
            (n, n, state, state, n),
        ).fetchone()
    if row:
        cid = row["id"]
        conn.execute(
            """UPDATE company SET phone = coalesce(phone, %s), email = coalesce(email, %s), address = coalesce(address, %s),
                   city = coalesce(city, %s), state = coalesce(state, %s), zip = coalesce(zip, %s), updated_at = now()
               WHERE id = %s""",
            (phone, p.email, p.address, p.city, state, p.zip, cid),
        )
    else:
        cid = conn.execute(
            """INSERT INTO company (name, norm_name, phone, email, address, city, state, zip)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (name, n, phone, p.email, p.address, p.city, state, p.zip),
        ).fetchone()["id"]
    if p.contact_name or p.email or phone:
        conn.execute(
            """INSERT INTO company_contact (company_id, name, email, phone, source_id) VALUES (%s,%s,%s,%s,%s)
               ON CONFLICT DO NOTHING""",
            (cid, p.contact_name, p.email, phone, source_id),
        )
    return cid


ROLE_EVENT = {"plan_holder": "plan_holder_added", "bidder": "results_posted", "awardee": "awarded", "sub": "sub_listed"}


def sync_participants(conn, stats, project_id, listing_id, source_id, parties: list[Party], emit: bool) -> None:
    results_emitted = False
    for p in parties:
        cid = upsert_company(conn, p, source_id)
        if not cid:
            continue
        row = conn.execute(
            """INSERT INTO participant (project_id, company_id, role, bid_amount, rank, contact_name, source_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (project_id, company_id, role) DO UPDATE
                 SET bid_amount = coalesce(EXCLUDED.bid_amount, participant.bid_amount),
                     rank = coalesce(EXCLUDED.rank, participant.rank)
               RETURNING (xmax = 0) AS inserted""",
            (project_id, cid, p.role, p.bid_amount, p.rank, p.contact_name, source_id),
        ).fetchone()
        if emit and row["inserted"]:
            if p.role == "bidder":
                if not results_emitted:
                    add_event(conn, stats, "results_posted", project_id, listing_id, source_id, {})
                    results_emitted = True
            else:
                add_event(conn, stats, ROLE_EVENT.get(p.role, "participant_added"), project_id, listing_id, source_id,
                          {"company": p.company_name, "company_id": cid})


def sync_documents(conn, stats, project_id, listing_id, source_id, docs: list[DocRef], emit: bool) -> None:
    for d in docs:
        row = conn.execute(
            """INSERT INTO document (project_id, listing_id, url, filename, kind, addendum_no, size_bytes, posted_at, requires_login)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (project_id, url) DO NOTHING RETURNING id""",
            (project_id, listing_id, d.url, d.filename, d.kind, d.addendum_no, d.size_bytes, d.posted_at, d.requires_login),
        ).fetchone()
        if row and emit:
            et = "addendum_posted" if d.kind == "addendum" else "document_added"
            add_event(conn, stats, et, project_id, listing_id, source_id, {"filename": d.filename, "url": d.url})


# --- main entry -------------------------------------------------------------------------------
def ingest_listing(conn, source: dict, lst: Listing, stats: Stats) -> dict:
    """Upsert one listing. Returns {'id', 'is_new', 'changed', 'project_id'}."""
    stats.listings += 1
    if not lst.state:
        lst.state = source.get("state")
    data = lst.data()
    if not lst.detail_loaded:
        # summary-only crawl: don't let missing docs/participants look like deletions
        data.pop("documents", None)
        data.pop("participants", None)
    h = listing_hash(data)
    existing = conn.execute(
        "SELECT id, project_id, data, content_hash FROM listing WHERE source_id = %s AND external_id = %s",
        (source["id"], lst.external_id),
    ).fetchone()

    if existing is None:
        agency_id = upsert_agency(conn, lst.agency_name, lst.state)
        pid, method, score = resolve_project(conn, source, data)
        created = pid is None
        if created:
            pid, method, score = create_project(conn, data, agency_id), "new", None
        lid = conn.execute(
            """INSERT INTO listing (source_id, external_id, project_id, match_method, match_score, url, title, data, raw,
                   content_hash, detail_fetched_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (source["id"], lst.external_id, pid, method, score, lst.url, lst.title, J(data), J(lst.raw), h,
             datetime.now(timezone.utc) if lst.detail_loaded else None),
        ).fetchone()["id"]
        stats.new += 1
        if created:
            add_event(conn, stats, "project_created", pid, lid, source["id"],
                      {"title": lst.title, "bid_due_at": data.get("bid_due_at")})
        else:
            add_event(conn, stats, "listing_added", pid, lid, source["id"],
                      {"source": source["key"], "match": method, "score": score})
        refresh_project(conn, pid)
        if lst.detail_loaded:
            sync_documents(conn, stats, pid, lid, source["id"], lst.documents, emit=not created)
            sync_participants(conn, stats, pid, lid, source["id"], lst.participants, emit=not created)
        return {"id": lid, "is_new": True, "changed": True, "project_id": pid}

    lid, pid = existing["id"], existing["project_id"]
    old = existing["data"]
    if lst.detail_loaded is False:
        # keep previously fetched docs/participants in stored data
        for k in ("documents", "participants"):
            if k in old:
                data[k] = old[k]
        h = listing_hash(data)
    changed = h != existing["content_hash"]
    conn.execute(
        """UPDATE listing SET last_seen_at = now(), removed_at = NULL,
               detail_fetched_at = CASE WHEN %s THEN now() ELSE detail_fetched_at END WHERE id = %s""",
        (lst.detail_loaded, lid),
    )
    if changed:
        stats.changed += 1
        for f, et in TRACKED.items():
            if old.get(f) != data.get(f) and not (old.get(f) in (None, "") and data.get(f) in (None, "")):
                # another source may already have reported the same change for this project
                dup = pid and conn.execute(
                    """SELECT 1 FROM event WHERE project_id = %s AND type = %s AND payload->>'field' = %s
                       AND payload->'new' = %s::jsonb AND detected_at > now() - interval '7 days' LIMIT 1""",
                    (pid, et, f, J(data.get(f))),
                ).fetchone()
                if not dup:
                    add_event(conn, stats, et, pid, lid, source["id"], {"field": f, "old": old.get(f), "new": data.get(f)})
        conn.execute(
            "UPDATE listing SET data = %s, raw = %s, content_hash = %s, title = %s, url = %s WHERE id = %s",
            (J(data), J(lst.raw), h, lst.title, lst.url, lid),
        )
        if pid:
            refresh_project(conn, pid)
    if pid and lst.detail_loaded:
        sync_documents(conn, stats, pid, lid, source["id"], lst.documents, emit=True)
        sync_participants(conn, stats, pid, lid, source["id"], lst.participants, emit=True)
    return {"id": lid, "is_new": False, "changed": changed, "project_id": pid}


def needs_detail(conn, source_id: int, lst: Listing, hot_days: int) -> bool:
    """Fetch details for new listings, listings whose summary changed, and hot (near bid date) listings."""
    row = conn.execute(
        "SELECT data, detail_fetched_at FROM listing WHERE source_id = %s AND external_id = %s",
        (source_id, lst.external_id),
    ).fetchone()
    if row is None or row["detail_fetched_at"] is None:
        return True
    old = row["data"]
    new = lst.data()
    for f in ("title", "bid_due_at", "status", "description", "qa_count", "prebid_at"):
        if new.get(f) is not None and old.get(f) != new.get(f):
            return True
    due = lst.bid_due_at
    now = datetime.now(timezone.utc)
    if due and now - timedelta(days=3) <= due <= now + timedelta(days=hot_days):
        return True
    return now - row["detail_fetched_at"] > timedelta(days=1)
