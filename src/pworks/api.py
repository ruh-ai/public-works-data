"""REST API (for Ruh + the CRM) and a simple built-in web viewer."""
from __future__ import annotations

import html
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse

from . import db, queries

app = FastAPI(title="Ruh Public Works Data", version="0.1.0")


# ------------------------------------------------------------------ JSON API
@app.get("/api/stats")
def api_stats():
    with db.connect() as c:
        return queries.stats(c)


@app.get("/api/projects")
def api_projects(state: str | None = None, q: str | None = None, status: str = "open", construction: bool = True,
                 trade: str | None = None, limit: int = Query(100, le=1000), offset: int = 0):
    with db.connect() as c:
        return queries.projects(c, state, q, status, construction, trade, limit, offset)


@app.get("/api/projects/{pid}")
def api_project(pid: int):
    with db.connect() as c:
        p = queries.project(c, pid)
    if not p:
        raise HTTPException(404)
    return p


@app.get("/api/events")
def api_events(since_id: int = 0, limit: int = Query(500, le=5000), type: list[str] | None = Query(None)):
    """Incremental sync: poll with since_id = last id you processed."""
    with db.connect() as c:
        return queries.events(c, since_id, limit, type)


@app.get("/api/companies")
def api_companies(state: str | None = None, q: str | None = None, role: str | None = None,
                  limit: int = Query(200, le=5000), offset: int = 0):
    with db.connect() as c:
        return queries.companies(c, state, q, role, limit, offset)


@app.get("/api/companies/{cid}")
def api_company(cid: int):
    with db.connect() as c:
        co = queries.company(c, cid)
    if not co:
        raise HTTPException(404)
    return co


@app.get("/api/sources")
def api_sources():
    with db.connect() as c:
        return queries.sources(c)


# ------------------------------------------------------------------ HTML viewer
CSS = """
body{font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;color:#1d2433;background:#f6f7f9}
header{background:#14213d;color:#fff;padding:12px 24px;display:flex;gap:24px;align-items:center}
header a{color:#cfd8ea;text-decoration:none;font-weight:500} header b{font-size:16px;color:#fff}
main{padding:20px 24px;max-width:1400px} h1{font-size:20px;margin:0 0 12px} h2{font-size:16px;margin:24px 0 8px}
table{border-collapse:collapse;width:100%;background:#fff;border:1px solid #e3e6eb}
th,td{padding:6px 10px;border-bottom:1px solid #eef0f3;text-align:left;vertical-align:top}
th{background:#f0f2f5;font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.03em;color:#4a5468}
a{color:#1f5bd8} .muted{color:#6b7385} .tiles{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:16px}
.tile{background:#fff;border:1px solid #e3e6eb;border-radius:6px;padding:10px 14px;min-width:130px}
.tile .n{font-size:22px;font-weight:600} .tile .l{font-size:12px;color:#6b7385}
.pill{display:inline-block;padding:1px 7px;border-radius:10px;background:#eef2fb;color:#28407a;font-size:12px;margin:1px}
.bad{color:#b42318} .ok{color:#067647} form{margin:0 0 12px;display:flex;gap:8px;flex-wrap:wrap}
input,select{padding:5px 8px;border:1px solid #cdd2db;border-radius:4px} button{padding:5px 12px}
"""


def e(v) -> str:
    return html.escape("" if v is None else str(v))


def fmt_dt(v) -> str:
    if not v:
        return ""
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v)
        except ValueError:
            return e(v)
    return v.strftime("%Y-%m-%d %H:%M")


def money(v) -> str:
    return f"${float(v):,.0f}" if v not in (None, "") else ""


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html><html><head><meta charset=utf-8><title>{e(title)}</title><style>{CSS}</style></head>
<body><header><b>Ruh Public Works Data</b><a href="/">Projects</a><a href="/companies">Contractors</a>
<a href="/events">Changes</a><a href="/sources">Sources</a><a href="/docs">API</a></header><main>{body}</main></body></html>"""
    )


@app.get("/", response_class=HTMLResponse)
def ui_home(state: str | None = None, q: str | None = None, status: str = "open", trade: str | None = None):
    with db.connect() as c:
        s = queries.stats(c)
        rows = queries.projects(c, state, q, status, True, trade, 500)
    tiles = "".join(
        f'<div class=tile><div class=n>{s[k]:,}</div><div class=l>{lbl}</div></div>'
        for k, lbl in [("projects_open_construction", "open construction bids"), ("projects", "projects tracked"),
                       ("multi_source_projects", "found on 2+ sources"), ("companies", "contractors"),
                       ("participants", "plan holders / bidders"), ("sources_enabled", "sources"),
                       ("events_24h", "changes (24h)")]
    )
    opts = lambda cur, vals: "".join(f"<option {'selected' if cur==v else ''} value='{v}'>{v or 'all'}</option>" for v in vals)  # noqa
    form = f"""<form><input name=q placeholder="Search title or agency" value="{e(q)}">
      <select name=state>{opts(state or '', ['', 'WA', 'OR', 'CA'])}</select>
      <select name=status>{opts(status, ['open', 'closed', 'awarded', 'all'])}</select>
      <input name=trade placeholder="trade (e.g. paving)" value="{e(trade)}"><button>Filter</button></form>"""
    trs = "".join(
        f"""<tr><td><a href="/projects/{r['id']}">{e(r['title'])}</a><div class=muted>{e(r['solicitation_no'])}</div></td>
        <td>{e(r['agency_name'])}</td><td>{e(r['state'])}</td><td>{fmt_dt(r['bid_due_at'])}</td>
        <td>{money(r['est_value'])}</td><td>{''.join(f'<span class=pill>{e(t)}</span>' for t in r['trades'])}</td>
        <td>{r['sources']}</td><td>{r['documents']}</td><td>{r['participants']}</td></tr>"""
        for r in rows
    )
    return page("Projects", f"""<h1>Bid opportunities</h1><div class=tiles>{tiles}</div>{form}
      <table><tr><th>Project</th><th>Agency</th><th>St</th><th>Bid due</th><th>Est.</th><th>Trades</th>
      <th>Sources</th><th>Docs</th><th>Plan holders / bidders</th></tr>{trs}</table>""")


@app.get("/projects/{pid}", response_class=HTMLResponse)
def ui_project(pid: int):
    with db.connect() as c:
        p = queries.project(c, pid)
    if not p:
        raise HTTPException(404)
    facts = "".join(
        f"<tr><th>{k}</th><td>{v}</td></tr>"
        for k, v in [("Agency", e(p["agency_name"])), ("Solicitation #", e(p["solicitation_no"])),
                     ("Status", e(p["status"])), ("Bid due", fmt_dt(p["bid_due_at"])), ("Pre-bid", fmt_dt(p["prebid_at"])),
                     ("Posted", fmt_dt(p["posted_at"])), ("Location", e(", ".join(x for x in (p["city"], p["county"], p["state"]) if x))),
                     ("Estimate", money(p["est_value"])), ("Category", e(p["category"])),
                     ("Trades", "".join(f"<span class=pill>{e(t)}</span>" for t in p["trades"])),
                     ("Contact", e(", ".join(str(v) for v in (p["contact"] or {}).values() if v)))]
    )
    listings = "".join(
        f"<tr><td>{e(l['source_name'])} <span class=muted>({e(l['platform'])}, tier {e(l['tier'])})</span></td>"
        f"<td><a href='{e(l['url'])}' target=_blank>{e(l['external_id'])}</a></td><td>{e(l['match_method'])}"
        f"{' ' + format(l['match_score'], '.2f') if l['match_score'] else ''}</td><td>{fmt_dt(l['first_seen_at'])}</td>"
        f"<td>{fmt_dt(l['last_seen_at'])}</td></tr>" for l in p["listings"]
    )
    docs = "".join(
        f"<tr><td><a href='{e(d['url'])}' target=_blank>{e(d['filename'] or d['url'])}</a></td><td>{e(d['kind'])}</td>"
        f"<td>{e(d['addendum_no'])}</td><td>{'login' if d['requires_login'] else 'open'}</td></tr>" for d in p["documents"]
    ) or "<tr><td colspan=4 class=muted>No documents captured yet</td></tr>"
    parts = "".join(
        f"<tr><td>{e(x['role'])}</td><td><a href='/companies/{x['company_id']}'>{e(x['name'])}</a></td><td>{e(x['city'])} {e(x['state'])}</td>"
        f"<td>{e(x['contact_name'])}</td><td>{e(x['phone'])}</td><td>{e(x['email'])}</td><td>{money(x['bid_amount'])}</td><td>{e(x['rank'])}</td></tr>"
        for x in p["participants"]
    ) or "<tr><td colspan=8 class=muted>None published (or not yet captured)</td></tr>"
    evs = "".join(
        f"<tr><td>{fmt_dt(v['detected_at'])}</td><td>{e(v['type'])}</td><td class=muted>{e(v['payload'])[:300]}</td></tr>" for v in p["events"]
    )
    return page(p["title"], f"""<h1>{e(p['title'])}</h1><table>{facts}</table>
      <h2>Description</h2><div style="white-space:pre-wrap;background:#fff;border:1px solid #e3e6eb;padding:10px">{e((p['description'] or '')[:5000])}</div>
      <h2>Found on {len(p['listings'])} source(s)</h2><table><tr><th>Source</th><th>Listing</th><th>Matched by</th><th>First seen</th><th>Last seen</th></tr>{listings}</table>
      <h2>Documents ({len(p['documents'])})</h2><table><tr><th>File</th><th>Kind</th><th>Addendum</th><th>Access</th></tr>{docs}</table>
      <h2>Plan holders / bidders ({len(p['participants'])})</h2><table><tr><th>Role</th><th>Company</th><th>Location</th><th>Contact</th><th>Phone</th><th>Email</th><th>Bid</th><th>Rank</th></tr>{parts}</table>
      <h2>Change history</h2><table><tr><th>When</th><th>Event</th><th>Details</th></tr>{evs}</table>""")


@app.get("/companies", response_class=HTMLResponse)
def ui_companies(state: str | None = None, q: str | None = None, role: str | None = None):
    with db.connect() as c:
        rows = queries.companies(c, state, q, role, 1000)
    trs = "".join(
        f"<tr><td><a href='/companies/{r['id']}'>{e(r['name'])}</a></td><td>{e(r['city'])}</td><td>{e(r['state'])}</td>"
        f"<td>{e(r['phone'])}</td><td>{e(r['email'])}</td><td>{r['projects']}</td><td>{r['plan_holder']}</td><td>{r['bids']}</td>"
        f"<td>{r['awards']}</td><td>{''.join(f'<span class=pill>{e(t)}</span>' for t in (r['trades'] or []))}</td>"
        f"<td class=muted>{e(r['licenses'])}</td></tr>"
        for r in rows
    )
    return page("Contractors", f"""<h1>Contractors seen on projects ({len(rows):,})</h1>
      <form><input name=q placeholder="Company name" value="{e(q)}"><input name=state placeholder="State" value="{e(state)}">
      <select name=role><option value="">any role</option><option>plan_holder</option><option>bidder</option><option>awardee</option></select>
      <button>Filter</button> <a href="/api/companies?limit=5000">JSON</a></form>
      <table><tr><th>Company</th><th>City</th><th>St</th><th>Phone</th><th>Email</th><th>Projects</th><th>Plan holder</th><th>Bids</th><th>Awards</th><th>Trades</th><th>Licenses</th></tr>{trs}</table>""")


@app.get("/companies/{cid}", response_class=HTMLResponse)
def ui_company(cid: int):
    with db.connect() as c:
        co = queries.company(c, cid)
    if not co:
        raise HTTPException(404)
    contacts = "".join(f"<tr><td>{e(x['name'])}</td><td>{e(x['email'])}</td><td>{e(x['phone'])}</td></tr>" for x in co["contacts"])
    lic = "".join(f"<tr><td>{e(x['board'])} {e(x['license_no'])}</td><td>{e(x['business_name'])}</td><td>{e(', '.join(x['classifications']))}</td><td>{e(x['status'])}</td><td>{e(x['expires_on'])}</td></tr>" for x in co["licenses"])
    projs = "".join(f"<tr><td><a href='/projects/{x['id']}'>{e(x['title'])}</a></td><td>{e(x['agency_name'])}</td><td>{e(x['state'])}</td><td>{fmt_dt(x['bid_due_at'])}</td><td>{e(x['role'])}</td><td>{money(x['bid_amount'])}</td><td>{e(x['rank'])}</td></tr>" for x in co["projects"])
    return page(co["name"], f"""<h1>{e(co['name'])}</h1><p class=muted>{e(co['address'])} {e(co['city'])} {e(co['state'])} · {e(co['phone'])} · {e(co['email'])}</p>
      <h2>Contacts</h2><table><tr><th>Name</th><th>Email</th><th>Phone</th></tr>{contacts}</table>
      <h2>Licenses</h2><table><tr><th>License</th><th>Name on license</th><th>Classifications</th><th>Status</th><th>Expires</th></tr>{lic}</table>
      <h2>Projects</h2><table><tr><th>Project</th><th>Agency</th><th>St</th><th>Bid due</th><th>Role</th><th>Bid</th><th>Rank</th></tr>{projs}</table>""")


@app.get("/events", response_class=HTMLResponse)
def ui_events():
    with db.connect() as c:
        rows = queries.recent_events(c, 300)
    trs = "".join(
        f"<tr><td>{fmt_dt(r['detected_at'])}</td><td>{e(r['type'])}</td><td><a href='/projects/{r['project_id']}'>{e(r['title'])}</a></td>"
        f"<td>{e(r['state'])}</td><td class=muted>{e(r['source_key'])}</td><td class=muted>{e(r['payload'])[:200]}</td></tr>"
        for r in rows
    )
    return page("Changes", f"<h1>Recent changes</h1><table><tr><th>When</th><th>Event</th><th>Project</th><th>St</th><th>Source</th><th>Details</th></tr>{trs}</table>")


@app.get("/sources", response_class=HTMLResponse)
def ui_sources():
    with db.connect() as c:
        rows = queries.sources(c)
    trs = "".join(
        f"<tr><td>{e(r['name'])}<div class=muted>{e(r['key'])}</div></td><td>{e(r['platform'])}</td><td>{e(r['state'])}</td><td>{e(r['tier'])}</td>"
        f"<td class={'ok' if r['consecutive_failures']==0 and r['last_success_at'] else 'bad'}>"
        f"{'ok' if r['consecutive_failures']==0 and r['last_success_at'] else ('disabled' if not r['enabled'] else ('pending' if not r['last_check_at'] else 'failing'))}</td>"
        f"<td>{r['active_listings']}</td><td>{fmt_dt(r['last_check_at'])}</td><td>{fmt_dt(r['next_check_at'])}</td>"
        f"<td class=bad>{e((r['last_error'] or '')[:160])}</td></tr>"
        for r in rows
    )
    return page("Sources", f"""<h1>Sources ({len(rows)})</h1><table><tr><th>Source</th><th>Platform</th><th>St</th><th>Tier</th><th>Health</th>
      <th>Listings</th><th>Last check</th><th>Next check</th><th>Last error</th></tr>{trs}</table>""")
