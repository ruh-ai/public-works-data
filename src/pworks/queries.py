"""Read queries shared by the API and the static export."""
from __future__ import annotations

from .normalize import norm_company, norm_text


def stats(conn) -> dict:
    q = lambda sql: conn.execute(sql).fetchone()["n"]  # noqa: E731
    return {
        "sources": q("SELECT count(*) n FROM source"),
        "sources_enabled": q("SELECT count(*) n FROM source WHERE enabled"),
        "sources_healthy": q("SELECT count(*) n FROM source WHERE enabled AND last_success_at IS NOT NULL AND consecutive_failures = 0"),
        "sources_failing": q("SELECT count(*) n FROM source WHERE enabled AND consecutive_failures > 0"),
        "projects": q("SELECT count(*) n FROM project"),
        "projects_open": q("SELECT count(*) n FROM project WHERE status = 'open'"),
        "projects_open_construction": q("SELECT count(*) n FROM project WHERE status = 'open' AND is_construction IS TRUE"),
        "listings": q("SELECT count(*) n FROM listing"),
        "multi_source_projects": q("SELECT count(*) n FROM (SELECT project_id FROM listing GROUP BY project_id HAVING count(*) > 1) x"),
        "documents": q("SELECT count(*) n FROM document"),
        "companies": q("SELECT count(*) n FROM company"),
        "participants": q("SELECT count(*) n FROM participant"),
        "licenses": q("SELECT count(*) n FROM license"),
        "events_24h": q("SELECT count(*) n FROM event WHERE detected_at > now() - interval '24 hours'"),
        "by_state": conn.execute(
            """SELECT state, count(*) FILTER (WHERE status='open') AS open, count(*) AS total
               FROM project GROUP BY state ORDER BY total DESC"""
        ).fetchall(),
        "by_platform": conn.execute(
            """SELECT s.platform, count(DISTINCT s.id) AS sources, count(l.id) AS listings
               FROM source s LEFT JOIN listing l ON l.source_id = s.id GROUP BY s.platform ORDER BY listings DESC"""
        ).fetchall(),
    }


def projects(conn, state=None, q=None, status="open", construction=True, trade=None, limit=100, offset=0) -> list[dict]:
    cond, p = ["true"], []
    if state:
        cond.append("p.state = %s"); p.append(state.upper())
    if status and status != "all":
        cond.append("p.status = %s"); p.append(status)
    if construction:
        cond.append("p.is_construction IS TRUE")
    if trade:
        cond.append("%s = ANY(p.trades)"); p.append(trade)
    if q:
        cond.append("(p.norm_title ILIKE %s OR lower(coalesce(p.agency_name,'')) ILIKE %s)")
        p += [f"%{norm_text(q)}%", f"%{q.lower()}%"]
    p += [limit, offset]
    return conn.execute(
        f"""SELECT p.id, p.title, p.agency_name, p.solicitation_no, p.status, p.bid_due_at, p.posted_at, p.state,
                   p.county, p.city, p.est_value, p.trades, p.is_construction, p.updated_at,
                   (SELECT count(*) FROM listing l WHERE l.project_id = p.id) AS sources,
                   (SELECT count(*) FROM document d WHERE d.project_id = p.id) AS documents,
                   (SELECT count(*) FROM participant x WHERE x.project_id = p.id) AS participants,
                   (SELECT l.url FROM listing l WHERE l.id = p.primary_listing_id) AS url
            FROM project p WHERE {' AND '.join(cond)}
            ORDER BY (p.bid_due_at IS NULL), p.bid_due_at ASC, p.id DESC LIMIT %s OFFSET %s""",
        p,
    ).fetchall()


def project(conn, pid: int) -> dict | None:
    pr = conn.execute("SELECT * FROM project WHERE id = %s", (pid,)).fetchone()
    if not pr:
        return None
    pr["listings"] = conn.execute(
        """SELECT l.id, l.external_id, l.url, l.title, l.match_method, l.match_score, l.first_seen_at, l.last_seen_at,
                  l.removed_at, s.key AS source_key, s.name AS source_name, s.platform, s.tier
           FROM listing l JOIN source s ON s.id = l.source_id WHERE l.project_id = %s ORDER BY s.priority DESC""",
        (pid,),
    ).fetchall()
    pr["documents"] = conn.execute(
        "SELECT id, url, filename, kind, addendum_no, size_bytes, posted_at, requires_login, text_chars FROM document WHERE project_id = %s ORDER BY kind, filename",
        (pid,),
    ).fetchall()
    pr["participants"] = conn.execute(
        """SELECT x.role, x.bid_amount, x.rank, x.contact_name, c.id AS company_id, c.name, c.city, c.state, c.phone, c.email
           FROM participant x JOIN company c ON c.id = x.company_id WHERE x.project_id = %s
           ORDER BY x.role, x.rank NULLS LAST, c.name""",
        (pid,),
    ).fetchall()
    pr["events"] = conn.execute(
        "SELECT e.id, e.type, e.payload, e.detected_at FROM event e WHERE e.project_id = %s ORDER BY e.id DESC LIMIT 200",
        (pid,),
    ).fetchall()
    return pr


def events(conn, since_id: int = 0, limit: int = 200, types: list[str] | None = None) -> list[dict]:
    cond, p = ["e.id > %s"], [since_id]
    if types:
        cond.append("e.type = ANY(%s)"); p.append(types)
    p.append(limit)
    return conn.execute(
        f"""SELECT e.id, e.type, e.payload, e.detected_at, e.project_id, p.title, p.state, s.key AS source_key
            FROM event e LEFT JOIN project p ON p.id = e.project_id LEFT JOIN source s ON s.id = e.source_id
            WHERE {' AND '.join(cond)} ORDER BY e.id ASC LIMIT %s""",
        p,
    ).fetchall()


def recent_events(conn, limit: int = 50) -> list[dict]:
    return conn.execute(
        """SELECT e.id, e.type, e.payload, e.detected_at, e.project_id, p.title, p.state, s.key AS source_key
           FROM event e LEFT JOIN project p ON p.id = e.project_id LEFT JOIN source s ON s.id = e.source_id
           WHERE e.type <> 'project_created' ORDER BY e.id DESC LIMIT %s""",
        (limit,),
    ).fetchall()


def companies(conn, state=None, q=None, role=None, limit=200, offset=0) -> list[dict]:
    cond, p = ["true"], []
    if state:
        cond.append("c.state = %s"); p.append(state.upper())
    if q:
        cond.append("c.norm_name ILIKE %s"); p.append(f"%{norm_company(q)}%")
    having = ""
    if role:
        having = "HAVING count(*) FILTER (WHERE x.role = %s) > 0"
    p_role = [role] if role else []
    return conn.execute(
        f"""SELECT c.id, c.name, c.city, c.state, c.phone, c.email,
                   count(DISTINCT x.project_id) AS projects,
                   count(*) FILTER (WHERE x.role = 'plan_holder') AS plan_holder,
                   count(*) FILTER (WHERE x.role = 'bidder') AS bids,
                   count(*) FILTER (WHERE x.role = 'awardee') AS awards,
                   max(p.bid_due_at) AS last_activity,
                   (SELECT string_agg(DISTINCT lc.board || ' ' || lc.license_no, ', ') FROM license lc WHERE lc.company_id = c.id) AS licenses,
                   (SELECT array_agg(DISTINCT t) FROM participant x2 JOIN project p2 ON p2.id = x2.project_id,
                        unnest(p2.trades) t WHERE x2.company_id = c.id) AS trades
            FROM company c JOIN participant x ON x.company_id = c.id JOIN project p ON p.id = x.project_id
            WHERE {' AND '.join(cond)}
            GROUP BY c.id {having}
            ORDER BY projects DESC, c.name LIMIT %s OFFSET %s""",
        p + p_role + [limit, offset],
    ).fetchall()


def company(conn, cid: int) -> dict | None:
    c = conn.execute("SELECT * FROM company WHERE id = %s", (cid,)).fetchone()
    if not c:
        return None
    c["contacts"] = conn.execute("SELECT name, title, email, phone FROM company_contact WHERE company_id = %s", (cid,)).fetchall()
    c["licenses"] = conn.execute(
        "SELECT state, board, license_no, business_name, classifications, status, expires_on, city, phone FROM license WHERE company_id = %s",
        (cid,),
    ).fetchall()
    c["projects"] = conn.execute(
        """SELECT p.id, p.title, p.agency_name, p.state, p.bid_due_at, p.status, x.role, x.bid_amount, x.rank
           FROM participant x JOIN project p ON p.id = x.project_id WHERE x.company_id = %s ORDER BY p.bid_due_at DESC NULLS LAST""",
        (cid,),
    ).fetchall()
    return c


def sources(conn) -> list[dict]:
    return conn.execute(
        """SELECT s.id, s.key, s.platform, s.name, s.url, s.state, s.tier, s.enabled, s.config, s.interval_minutes, s.next_check_at,
                  s.last_check_at, s.last_success_at, s.last_changed_at, s.last_error, s.consecutive_failures,
                  s.last_listing_count,
                  (SELECT count(*) FROM listing l WHERE l.source_id = s.id AND l.removed_at IS NULL) AS active_listings
           FROM source s ORDER BY s.state NULLS FIRST, s.platform, s.name"""
    ).fetchall()
