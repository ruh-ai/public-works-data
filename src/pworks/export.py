"""Static, self-contained HTML snapshot of the database (projects, contractors, changes, sources)."""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from . import db, queries


def _default(o):
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    return str(o)


def collect(conn, max_projects: int = 4000, max_companies: int = 3000) -> dict:
    projects = conn.execute(
        """SELECT p.id, p.title, p.agency_name, p.solicitation_no, p.status, p.bid_due_at, p.posted_at, p.state, p.city,
                  p.county, p.est_value, p.trades, p.is_construction, left(p.description, 1500) AS description,
                  (SELECT l.url FROM listing l WHERE l.id = p.primary_listing_id) AS url,
                  (SELECT json_agg(json_build_object('source', s.name, 'platform', s.platform, 'url', l.url, 'match', l.match_method))
                     FROM listing l JOIN source s ON s.id = l.source_id WHERE l.project_id = p.id) AS listings,
                  (SELECT json_agg(json_build_object('f', d.filename, 'u', d.url, 'k', d.kind) ORDER BY d.kind, d.filename)
                     FROM document d WHERE d.project_id = p.id) AS documents,
                  (SELECT json_agg(json_build_object('role', x.role, 'company', c.name, 'cid', c.id, 'phone', c.phone,
                                                     'email', c.email, 'amount', x.bid_amount, 'rank', x.rank)
                                   ORDER BY x.role, x.rank NULLS LAST, c.name)
                     FROM participant x JOIN company c ON c.id = x.company_id WHERE x.project_id = p.id) AS participants
           FROM project p
           WHERE p.is_construction IS NOT FALSE
           ORDER BY (p.status = 'open') DESC, p.bid_due_at DESC NULLS LAST LIMIT %s""",
        (max_projects,),
    ).fetchall()
    return {
        "generated_at": datetime.now().astimezone().isoformat(),
        "stats": queries.stats(conn),
        "projects": projects,
        "companies": queries.companies(conn, limit=max_companies),
        "events": queries.recent_events(conn, 300),
        "sources": queries.sources(conn),
    }


def write(out: str) -> dict:
    with db.connect() as conn:
        data = collect(conn)
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, default=_default, separators=(",", ":")).replace("</", "<\\/")
    path.write_text(TEMPLATE.replace("__DATA__", payload))
    return {"out": str(path), "projects": len(data["projects"]), "companies": len(data["companies"]),
            "bytes": path.stat().st_size}


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ruh Public Works Data — prototype snapshot</title>
<style>
:root{--bg:#f6f7f9;--fg:#1d2433;--muted:#6b7385;--line:#e3e6eb;--card:#fff;--accent:#1f5bd8;--head:#14213d;--pill:#eef2fb;--pillfg:#28407a;--ok:#067647;--bad:#b42318}
@media (prefers-color-scheme:dark){:root{--bg:#0f131a;--fg:#e6e9ef;--muted:#9aa3b2;--line:#273041;--card:#161c26;--accent:#7aa7ff;--head:#0a0e14;--pill:#1f2a40;--pillfg:#b9cbf3;--ok:#4ade80;--bad:#f87171}}
*{box-sizing:border-box}body{font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;color:var(--fg);background:var(--bg)}
header{background:var(--head);color:#fff;padding:12px 20px;display:flex;gap:18px;align-items:center;flex-wrap:wrap}
header b{font-size:16px}header .tab{color:#cfd8ea;cursor:pointer;padding:4px 2px;border-bottom:2px solid transparent}
header .tab.on{color:#fff;border-color:#7aa7ff}header .gen{margin-left:auto;font-size:12px;color:#9fb0cc}
main{padding:16px 20px;max-width:1500px;margin:0 auto}
.tiles{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:14px}.tile{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px 14px;min-width:120px}
.tile .n{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums}.tile .l{font-size:12px;color:var(--muted)}
.bar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}input,select{padding:6px 8px;border:1px solid var(--line);border-radius:4px;background:var(--card);color:var(--fg)}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line)}
th,td{padding:6px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.03em;color:var(--muted);position:sticky;top:0;background:var(--card)}
td.num{text-align:right;font-variant-numeric:tabular-nums}a{color:var(--accent)}.muted{color:var(--muted)}
.pill{display:inline-block;padding:0 7px;border-radius:10px;background:var(--pill);color:var(--pillfg);font-size:12px;margin:1px}
tr.p{cursor:pointer}tr.p:hover td{background:rgba(127,127,127,.07)}.detail td{background:rgba(127,127,127,.05)}
.detail .box{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px}.detail h4{margin:4px 0;font-size:12px;text-transform:uppercase;color:var(--muted)}
.ok{color:var(--ok)}.bad{color:var(--bad)}.note{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--accent);padding:8px 12px;margin-bottom:12px;font-size:13px}
.hidden{display:none}
</style></head><body>
<header><b>Ruh Public Works Data</b><span class="tab on" data-t="projects">Projects</span><span class="tab" data-t="companies">Contractors</span>
<span class="tab" data-t="events">Changes</span><span class="tab" data-t="sources">Sources</span><span class="gen" id="gen"></span></header>
<main>
<div class="note">Prototype snapshot of the live pipeline (WA / OR / CA pilot). Data was crawled automatically from public bid sources; click a project row for its sources, documents and plan holders.</div>
<div class="tiles" id="tiles"></div>
<section id="projects"><div class="bar"><input id="pq" placeholder="Search title / agency / trade" size="34">
<select id="pst"><option value="">All states</option><option>WA</option><option>OR</option><option>CA</option></select>
<select id="pstat"><option value="open">Open</option><option value="">Any status</option><option value="closed">Closed</option><option value="awarded">Awarded</option></select>
<select id="pmulti"><option value="">Any # of sources</option><option value="2">Found on 2+ sources</option></select>
<select id="pparts"><option value="">Any</option><option value="1">Has plan holders / bidders</option></select><span class="muted" id="pcount"></span></div>
<table><thead><tr><th>Project</th><th>Agency</th><th>St</th><th>Bid due</th><th class="num">Est.</th><th>Trades</th><th class="num">Src</th><th class="num">Docs</th><th class="num">Firms</th></tr></thead><tbody id="ptb"></tbody></table></section>
<section id="companies" class="hidden"><div class="bar"><input id="cq" placeholder="Search company" size="30"><select id="cst"><option value="">All states</option><option>WA</option><option>OR</option><option>CA</option></select><span class="muted" id="ccount"></span></div>
<table><thead><tr><th>Company</th><th>City</th><th>St</th><th>Phone</th><th>Email</th><th class="num">Projects</th><th class="num">Plan holder</th><th class="num">Bids</th><th class="num">Awards</th><th>Trades</th><th>License</th></tr></thead><tbody id="ctb"></tbody></table></section>
<section id="events" class="hidden"><table><thead><tr><th>When</th><th>Change</th><th>Project</th><th>St</th><th>Source</th><th>Details</th></tr></thead><tbody id="etb"></tbody></table></section>
<section id="sources" class="hidden"><table><thead><tr><th>Source</th><th>Platform</th><th>St</th><th>Tier</th><th>Health</th><th class="num">Listings</th><th>Last check</th><th>Error</th></tr></thead><tbody id="stb"></tbody></table></section>
</main>
<script>
const D=__DATA__;
const $=s=>document.querySelector(s),esc=v=>v==null?"":String(v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const dt=v=>v?new Date(v).toLocaleString([], {year:"numeric",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"}):"";
const money=v=>v==null?"":"$"+Math.round(v).toLocaleString();
const pills=a=>(a||[]).map(t=>`<span class="pill">${esc(t)}</span>`).join("");
$("#gen").textContent="Snapshot "+dt(D.generated_at);
const S=D.stats;[["projects_open_construction","open construction bids"],["projects","projects tracked"],["multi_source_projects","found on 2+ sources"],["documents","documents"],["companies","contractors"],["participants","plan holders / bidders"],["licenses","license records"],["sources_enabled","sources"],["events_24h","changes (24h)"]]
 .forEach(([k,l])=>$("#tiles").insertAdjacentHTML("beforeend",`<div class="tile"><div class="n">${(S[k]||0).toLocaleString()}</div><div class="l">${l}</div></div>`));
document.querySelectorAll(".tab").forEach(t=>t.onclick=()=>{document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("on",x===t));["projects","companies","events","sources"].forEach(id=>$("#"+id).classList.toggle("hidden",id!==t.dataset.t));});
function renderP(){const q=$("#pq").value.toLowerCase(),st=$("#pst").value,stat=$("#pstat").value,multi=$("#pmulti").value,parts=$("#pparts").value;
 const rows=D.projects.filter(p=>(!st||p.state===st)&&(!stat||p.status===stat)&&(!multi||(p.listings||[]).length>=2)&&(!parts||(p.participants||[]).length)&&(!q||[p.title,p.agency_name,(p.trades||[]).join(" ")].join(" ").toLowerCase().includes(q)));
 $("#pcount").textContent=rows.length.toLocaleString()+" projects";
 $("#ptb").innerHTML=rows.slice(0,800).map(p=>`<tr class="p" data-id="${p.id}"><td><b>${esc(p.title)}</b><div class="muted">${esc(p.solicitation_no)}</div></td><td>${esc(p.agency_name)}</td><td>${esc(p.state)}</td><td>${dt(p.bid_due_at)}</td><td class="num">${money(p.est_value)}</td><td>${pills(p.trades)}</td><td class="num">${(p.listings||[]).length}</td><td class="num">${(p.documents||[]).length}</td><td class="num">${(p.participants||[]).length}</td></tr>`).join("");
 document.querySelectorAll("tr.p").forEach(tr=>tr.onclick=()=>toggle(tr));}
function toggle(tr){const n=tr.nextElementSibling;if(n&&n.classList.contains("detail")){n.remove();return;}const p=D.projects.find(x=>x.id==tr.dataset.id);
 const L=(p.listings||[]).map(l=>`<div><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.source)}</a> <span class="muted">${esc(l.platform)} · matched by ${esc(l.match)}</span></div>`).join("");
 const Dd=(p.documents||[]).slice(0,60).map(d=>`<div><a href="${esc(d.u)}" target="_blank" rel="noopener">${esc(d.f||d.u)}</a> <span class="muted">${esc(d.k)}</span></div>`).join("")||'<span class="muted">none captured</span>';
 const P=(p.participants||[]).map(x=>`<div><span class="pill">${esc(x.role)}</span> ${esc(x.company)} <span class="muted">${esc(x.phone)} ${esc(x.email)}</span> ${x.amount?money(x.amount):""} ${x.rank?"#"+x.rank:""}</div>`).join("")||'<span class="muted">none published</span>';
 tr.insertAdjacentHTML("afterend",`<tr class="detail"><td colspan="9"><div class="box"><div><h4>Description</h4><div style="white-space:pre-wrap">${esc((p.description||"").slice(0,1200))||'<span class="muted">—</span>'}</div><h4>Location</h4>${esc([p.city,p.county,p.state].filter(Boolean).join(", "))}</div><div><h4>Found on</h4>${L}<h4>Documents</h4>${Dd}</div><div><h4>Plan holders / bidders</h4>${P}</div></div></td></tr>`);}
function renderC(){const q=$("#cq").value.toLowerCase(),st=$("#cst").value;const rows=D.companies.filter(c=>(!st||c.state===st)&&(!q||c.name.toLowerCase().includes(q)));
 $("#ccount").textContent=rows.length.toLocaleString()+" companies";
 $("#ctb").innerHTML=rows.slice(0,1500).map(c=>`<tr><td>${esc(c.name)}</td><td>${esc(c.city)}</td><td>${esc(c.state)}</td><td>${esc(c.phone)}</td><td>${esc(c.email)}</td><td class="num">${c.projects}</td><td class="num">${c.plan_holder}</td><td class="num">${c.bids}</td><td class="num">${c.awards}</td><td>${pills(c.trades)}</td><td class="muted">${esc(c.licenses)}</td></tr>`).join("");}
$("#etb").innerHTML=D.events.map(e=>`<tr><td>${dt(e.detected_at)}</td><td><span class="pill">${esc(e.type)}</span></td><td>${esc(e.title)}</td><td>${esc(e.state)}</td><td class="muted">${esc(e.source_key)}</td><td class="muted">${esc(JSON.stringify(e.payload)).slice(0,200)}</td></tr>`).join("")||'<tr><td colspan="6" class="muted">No changes detected yet — changes appear after sources are re-crawled.</td></tr>';
$("#stb").innerHTML=D.sources.map(s=>{const ok=s.enabled&&s.last_success_at&&!s.consecutive_failures;return `<tr><td>${esc(s.name)}<div class="muted">${esc(s.key)}</div></td><td>${esc(s.platform)}</td><td>${esc(s.state)}</td><td>${esc(s.tier)}</td><td class="${ok?"ok":"bad"}">${!s.enabled?"disabled":ok?"ok":s.last_check_at?"failing":"pending"}</td><td class="num">${s.active_listings}</td><td>${dt(s.last_check_at)}</td><td class="bad">${esc((s.last_error||"").slice(0,140))}</td></tr>`}).join("");
["#pq","#pst","#pstat","#pmulti","#pparts"].forEach(s=>$(s).oninput=renderP);["#cq","#cst"].forEach(s=>$(s).oninput=renderC);renderP();renderC();
</script></body></html>"""
