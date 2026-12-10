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
           WHERE p.is_construction IS TRUE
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
    """Write index.html + data.json side by side (the page fetches the JSON)."""
    with db.connect() as conn:
        data = collect(conn)
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    (path.parent / "data.json").write_text(json.dumps(data, default=_default, separators=(",", ":")))
    path.write_text(TEMPLATE)
    return {"out": str(path), "projects": len(data["projects"]), "companies": len(data["companies"]),
            "bytes": (path.parent / "data.json").stat().st_size}


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Public works bid data prototype</title>
<meta name="claude:search" content="A prototype browser for construction bid opportunities collected automatically from public agency websites in Washington, Oregon and California. Search and filter open projects, open one to see every source it was found on, its documents and its plan holders and bidders, and browse the contractors seen on those projects. Clean white report styling with a yellow highlight on the key figure.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
/* VOICE: a newspaper graphics desk reporting on its own data, plain and exact.
   IDEA: the daily bid bulletin contractors used to read, now live.
   PICTURE: the project table itself, with the headline figure set on a yellow slab above it.
   COLOUR and TYPE: white, ink #101418, slate, one warm yellow #ffd84a behind the key figure; Manrope throughout.
   LAYOUT: figure first, then coverage bars, then tabs for projects / contractors / changes / sources. */
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#101418);--ink:light-dark(#101418,#e9edf2);--muted:light-dark(#5b6573,#9aa5b4);
--line:light-dark(#e4e7ec,#252c36);--soft:light-dark(#f4f6f8,#171d25);--slab:#ffd84a;--slabink:#101418;--accent:light-dark(#1f4fd1,#8fb0ff);--ok:light-dark(#067647,#5ad08f);--bad:light-dark(#b42318,#ff8a80)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Manrope,system-ui,-apple-system,Segoe UI,sans-serif;overflow-x:clip}
.band{padding:clamp(20px,3.5vw,48px) max(4vw,16px);max-width:1320px;margin:0 auto}
h1{font-size:clamp(30px,4.4vw,48px);line-height:1.05;margin:0 0 10px;font-weight:700;text-wrap:balance;letter-spacing:-.01em}
.lede{color:var(--muted);max-width:70ch;margin:0}
.slab{display:inline-block;background:var(--slab);color:var(--slabink);padding:0 .18em;border-radius:3px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:1px;background:var(--line);border:1px solid var(--line);margin:22px 0 0}
.kpi{background:var(--bg);padding:12px 14px}.kpi b{display:block;font-size:24px;font-variant-numeric:tabular-nums;font-weight:700}.kpi span{font-size:13px;color:var(--muted)}
.cov{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));gap:28px;margin-top:26px}
.cov h3{font-size:13px;margin:0 0 8px;color:var(--muted);font-weight:600}
.bar{display:grid;grid-template-columns:9em minmax(0,1fr) 4.5em;gap:10px;align-items:center;font-size:14px;margin:5px 0}
.bar i{display:block;height:12px;background:var(--ink);border-radius:2px;opacity:.85}.bar .n{text-align:right;font-variant-numeric:tabular-nums}
nav{display:flex;gap:4px;flex-wrap:wrap;border-bottom:1px solid var(--line);margin-top:8px;position:sticky;top:0;background:var(--bg);z-index:5}
nav button{font:600 15px Manrope,sans-serif;background:none;border:0;border-bottom:3px solid transparent;color:var(--muted);padding:12px 12px;min-height:44px;cursor:pointer}
nav button[aria-selected=true]{color:var(--ink);border-color:var(--slab)}nav button:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.tools{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:14px 0}
input,select{font:16px Manrope,sans-serif;padding:8px 10px;min-height:44px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink)}
input[type=search]{flex:1 1 240px}.count{color:var(--muted);font-size:14px;margin-left:auto}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}
th,td{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:600;white-space:nowrap}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td.d{white-space:nowrap}tr.p{cursor:pointer}tr.p:hover td{background:var(--soft)}tr.p td:first-child b{font-weight:600}
.sub{color:var(--muted);font-size:13px}.tag{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;background:var(--soft);border:1px solid var(--line);margin:1px 2px 1px 0;white-space:nowrap}
.st-open{color:var(--ok);font-weight:600}.st-awarded{color:var(--accent);font-weight:600}
.det td{background:var(--soft)}.det .g{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:20px;padding:6px 2px}
.det h4{margin:0 0 6px;font-size:13px;color:var(--muted)}.det p{margin:0 0 6px;white-space:pre-wrap;max-width:70ch}
.det .row{padding:3px 0;border-bottom:1px dashed var(--line);font-size:14px}a{color:var(--accent)}
.ok{color:var(--ok)}.bad{color:var(--bad)}.empty{color:var(--muted);padding:24px 0}.hidden{display:none}
#loading{padding:40px 0;color:var(--muted)}
footer{color:var(--muted);font-size:13px;border-top:1px solid var(--line)}
@media(max-width:600px){table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px;border-bottom:1px solid var(--line)}.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:7.5em;text-align:start}.stack td::before{content:attr(data-l);float:inline-start;width:7em;margin-inline-start:-7.5em;color:var(--muted);font-size:12px}.stack td:empty{display:none}.bar{grid-template-columns:7em minmax(0,1fr) 3.5em}}
@media(prefers-reduced-motion:no-preference){.det td{animation:f .18s ease-out}@keyframes f{from{opacity:0}to{opacity:1}}}
</style><script>new MutationObserver(()=>{for(const c of document.querySelectorAll('.stack td:not([data-l])')){let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}).observe(document,{childList:true,subtree:true})</script></head>
<body>
<section class="band">
<h1 id="headline">Public works bids, collected automatically</h1>
<p class="lede" id="lede">Loading the latest crawl…</p>
<div class="kpis" id="kpis"></div>
<div class="cov"><div><h3>Open construction bids by state</h3><div id="bystate"></div></div><div><h3>Listings by source type</h3><div id="byplat"></div></div></div>
</section>
<section class="band" style="padding-top:0">
<nav role="tablist"><button role="tab" aria-selected="true" data-t="projects">Projects</button><button role="tab" aria-selected="false" data-t="companies">Contractors</button><button role="tab" aria-selected="false" data-t="events">Changes</button><button role="tab" aria-selected="false" data-t="sources">Sources</button></nav>
<div id="loading">Loading data… <span id="prog"></span></div>
<div id="projects" class="hidden">
 <div class="tools"><input type="search" id="pq" placeholder="Search title, agency or trade" aria-label="Search projects">
 <select id="pst" aria-label="State"><option value="">All states</option><option>WA</option><option>OR</option><option>CA</option></select>
 <select id="pstat" aria-label="Status"><option value="open">Open</option><option value="">Any status</option><option value="closed">Closed</option><option value="awarded">Awarded</option></select>
 <select id="pfil" aria-label="Show"><option value="">All projects</option><option value="multi">On 2+ sources</option><option value="firms">With plan holders / bidders</option><option value="docs">With documents</option></select>
 <span class="count" id="pcount"></span></div>
 <div class="scroll"><table class="stack"><thead><tr><th>Project</th><th>Agency</th><th>State</th><th>Bid due</th><th class="n">Estimate</th><th>Trades</th><th class="n">Sources</th><th class="n">Docs</th><th class="n">Firms</th></tr></thead><tbody id="ptb"></tbody></table></div>
 <div class="empty hidden" id="pempty">No projects match these filters.</div>
</div>
<div id="companies" class="hidden">
 <div class="tools"><input type="search" id="cq" placeholder="Search company" aria-label="Search contractors">
 <select id="cst" aria-label="State"><option value="">All states</option><option>WA</option><option>OR</option><option>CA</option></select>
 <select id="crole" aria-label="Role"><option value="">Any role</option><option value="b">Has bid or won</option><option value="l">Licensed in WA/OR</option></select>
 <span class="count" id="ccount"></span></div>
 <div class="scroll"><table class="stack"><thead><tr><th>Company</th><th>Location</th><th>Phone</th><th>Email</th><th class="n">Projects</th><th class="n">Plan holder</th><th class="n">Bids</th><th class="n">Awards</th><th>Trades</th><th>License</th></tr></thead><tbody id="ctb"></tbody></table></div>
</div>
<div id="events" class="hidden"><p class="sub">Changes detected when sources were re-checked: new addenda, date changes, plan holders, results, awards.</p>
 <div class="scroll"><table class="stack"><thead><tr><th>Detected</th><th>Change</th><th>Project</th><th>State</th><th>Detail</th></tr></thead><tbody id="etb"></tbody></table></div></div>
<div id="sources" class="hidden"><div class="tools"><select id="sfil" aria-label="Source filter"><option value="">All sources</option><option value="on">Crawled</option><option value="off">Not crawled (blocked / needs key)</option></select><span class="count" id="scount"></span></div>
 <div class="scroll"><table class="stack"><thead><tr><th>Source</th><th>Type</th><th>State</th><th>Tier</th><th>Health</th><th class="n">Listings</th><th>Last checked</th><th>Note</th></tr></thead><tbody id="stb"></tbody></table></div></div>
</section>
<footer class="band" id="foot">Prototype data. Projects and contractors were collected automatically from public sources and may contain errors.</footer>
<script>
{
const $=s=>document.querySelector(s);
const esc=v=>v==null?"":String(v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=n=>(n||0).toLocaleString();
const dt=v=>v?new Date(v).toLocaleString([], {month:"short",day:"numeric",year:"numeric",hour:"numeric",minute:"2-digit"}):"";
const day=v=>v?new Date(v).toLocaleDateString([], {month:"short",day:"numeric",year:"numeric"}):"";
const money=v=>v==null?"":"$"+Math.round(v).toLocaleString();
const tags=a=>(a||[]).map(t=>`<span class="tag">${esc(t.replace("_"," "))}</span>`).join("");
const PLAT={civicplus:"City / county sites",opengov:"OpenGov",caltrans:"Caltrans",wsdot:"WSDOT",odot:"ODOT",samgov:"SAM.gov",planetbids:"PlanetBids",questcdn:"QuestCDN",bonfire:"Bonfire"};
let D=null;
function bars(el,rows){const max=Math.max(1,...rows.map(r=>r[1]));el.innerHTML=rows.map(([l,n])=>`<div class="bar"><span>${esc(l)}</span><i style="width:${Math.max(2,100*n/max)}%"></i><span class="n">${fmt(n)}</span></div>`).join("")}
function head(){const S=D.stats;const open=S.projects_open_construction;
 $("#headline").innerHTML=`<span class="slab">${fmt(open)}</span> open construction bids across Washington, Oregon and California`;
 $("#lede").textContent=`Collected automatically from ${fmt(S.sources_healthy)} working sources and deduplicated into ${fmt(S.projects)} projects. ${fmt(S.companies)} contractors and suppliers appear on them as plan holders, bidders or winners. Snapshot taken ${dt(D.generated_at)}.`;
 $("#kpis").innerHTML=[[S.projects,"projects tracked"],[S.multi_source_projects,"found on 2+ sources, merged"],[S.documents,"documents indexed"],[S.participants,"plan holders, bidders and awards"],[S.companies,"contractors"],[S.licenses,"state license records"],[S.events_24h,"changes detected, last 24h"]].map(([n,l])=>`<div class="kpi"><b>${fmt(n)}</b><span>${l}</span></div>`).join("");
 const bs={};D.projects.forEach(p=>{if(p.status==="open")bs[p.state||"?"]=(bs[p.state||"?"]||0)+1});
 bars($("#bystate"),["WA","OR","CA"].map(s=>[{WA:"Washington",OR:"Oregon",CA:"California"}[s],bs[s]||0]));
 bars($("#byplat"),S.by_platform.filter(r=>r.listings>0).map(r=>[PLAT[r.platform]||r.platform,r.listings]));}
function renderP(){const q=$("#pq").value.trim().toLowerCase(),st=$("#pst").value,stat=$("#pstat").value,f=$("#pfil").value;
 const rows=D.projects.filter(p=>(!st||p.state===st)&&(!stat||p.status===stat)&&(f!=="multi"||(p.listings||[]).length>1)&&(f!=="firms"||(p.participants||[]).length)&&(f!=="docs"||(p.documents||[]).length)&&(!q||`${p.title} ${p.agency_name} ${(p.trades||[]).join(" ")} ${p.solicitation_no||""}`.toLowerCase().includes(q)));
 if(stat==="open")rows.sort((a,b)=>(a.bid_due_at||"9")<(b.bid_due_at||"9")?-1:1);
 $("#pcount").textContent=`${fmt(rows.length)} projects`;$("#pempty").classList.toggle("hidden",rows.length>0);
 $("#ptb").innerHTML=rows.slice(0,600).map(p=>`<tr class="p" tabindex="0" data-id="${p.id}"><td><b>${esc(p.title)}</b><div class="sub">${esc(p.solicitation_no)} <span class="st-${esc(p.status)}">${esc(p.status)}</span></div></td><td>${esc(p.agency_name)}</td><td>${esc(p.state)}</td><td class="d">${day(p.bid_due_at)}</td><td class="n">${money(p.est_value)}</td><td>${tags(p.trades)}</td><td class="n">${(p.listings||[]).length}</td><td class="n">${(p.documents||[]).length}</td><td class="n">${(p.participants||[]).length}</td></tr>`).join("");}
function open(tr){const n=tr.nextElementSibling;if(n&&n.classList.contains("det")){n.remove();return}
 const p=D.projects.find(x=>x.id==tr.dataset.id);if(!p)return;
 const L=(p.listings||[]).map(l=>`<div class="row"><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.source)}</a> <span class="sub">${esc(PLAT[l.platform]||l.platform)}${l.match&&l.match!=="new"?" · merged by "+esc(l.match.replace("_"," ")):""}</span></div>`).join("");
 const Dd=(p.documents||[]).slice(0,40).map(d=>`<div class="row"><a href="${esc(d.u)}" target="_blank" rel="noopener">${esc(d.f||"file")}</a> <span class="sub">${esc(d.k)}</span></div>`).join("")||'<div class="sub">None captured</div>';
 const P=(p.participants||[]).map(x=>`<div class="row"><span class="tag">${esc(x.role.replace("_"," "))}</span> ${esc(x.company)}${x.rank?` <span class="sub">#${x.rank}</span>`:""} ${x.amount?`<b>${money(x.amount)}</b>`:""} <span class="sub">${esc(x.phone||"")} ${esc(x.email||"")}</span></div>`).join("")||'<div class="sub">None published</div>';
 tr.insertAdjacentHTML("afterend",`<tr class="det"><td colspan="9"><div class="g"><div><h4>Scope</h4><p>${esc((p.description||"").slice(0,1400))||"—"}</p><h4>Location</h4><p>${esc([p.city,p.county,p.state].filter(Boolean).join(", "))||"—"}</p></div><div><h4>Found on</h4>${L}<h4 style="margin-top:12px">Documents (${(p.documents||[]).length})</h4>${Dd}</div><div><h4>Plan holders, bidders, awards (${(p.participants||[]).length})</h4>${P}</div></div></td></tr>`);}
function renderC(){const q=$("#cq").value.trim().toLowerCase(),st=$("#cst").value,r=$("#crole").value;
 const rows=D.companies.filter(c=>(!st||c.state===st)&&(!q||c.name.toLowerCase().includes(q))&&(r!=="b"||c.bids+c.awards>0)&&(r!=="l"||c.licenses));
 $("#ccount").textContent=`${fmt(rows.length)} companies`;
 $("#ctb").innerHTML=rows.slice(0,1500).map(c=>`<tr><td><b>${esc(c.name)}</b></td><td>${esc([c.city,c.state].filter(Boolean).join(", "))}</td><td class="d">${esc(c.phone)}</td><td>${esc(c.email)}</td><td class="n">${c.projects}</td><td class="n">${c.plan_holder}</td><td class="n">${c.bids}</td><td class="n">${c.awards}</td><td>${tags(c.trades)}</td><td class="sub">${esc(c.licenses)}</td></tr>`).join("");}
const EV={addendum_posted:"Addendum posted",document_added:"Document added",bid_date_changed:"Bid date changed",status_changed:"Status changed",plan_holder_added:"Plan holder added",results_posted:"Bid results posted",awarded:"Awarded",listing_added:"Found on another source",field_changed:"Details changed",listing_removed:"Removed from a source",sub_listed:"Subcontractor listed",qa_updated:"Q&A updated"};
function detail(e){const p=e.payload||{};if(p.field)return `${esc(p.field.replace("_"," "))}: ${esc(String(p.old??"—").slice(0,40))} → ${esc(String(p.new??"—").slice(0,40))}`;return esc(p.company||p.filename||p.source||"")}
function renderE(){$("#etb").innerHTML=D.events.map(e=>`<tr><td class="d">${dt(e.detected_at)}</td><td>${esc(EV[e.type]||e.type)}</td><td>${esc(e.title)}</td><td>${esc(e.state)}</td><td class="sub">${detail(e)}</td></tr>`).join("")||'<tr><td colspan="5" class="empty">No changes yet: they appear once sources are re-checked.</td></tr>'}
function renderS(){const f=$("#sfil").value;const rows=D.sources.filter(s=>!f||(f==="on")===!!s.enabled);$("#scount").textContent=`${fmt(rows.length)} sources`;
 $("#stb").innerHTML=rows.map(s=>{const ok=s.enabled&&s.last_success_at&&!s.consecutive_failures;const h=!s.enabled?"not crawled":ok?"ok":s.last_check_at?"failing":"pending";
 return `<tr><td><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a></td><td>${esc(PLAT[s.platform]||s.platform)}</td><td>${esc(s.state)}</td><td>${esc(s.tier)}</td><td class="${ok?"ok":s.enabled?"bad":"sub"}">${h}</td><td class="n">${fmt(s.active_listings)}</td><td class="d">${dt(s.last_check_at)}</td><td class="sub">${esc(((s.config&&s.config.note)||s.last_error||"").slice(0,120))}</td></tr>`}).join("")}
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>{document.querySelectorAll("nav button").forEach(x=>x.setAttribute("aria-selected",x===b));["projects","companies","events","sources"].forEach(id=>$("#"+id).classList.toggle("hidden",id!==b.dataset.t||!D));try{localStorage.setItem("pw-tab",b.dataset.t)}catch(e){}});
$("#ptb").addEventListener("click",e=>{const tr=e.target.closest("tr.p");if(tr&&!e.target.closest("a"))open(tr)});
$("#ptb").addEventListener("keydown",e=>{if(e.key==="Enter"){const tr=e.target.closest("tr.p");if(tr)open(tr)}});
["#pq","#pst","#pstat","#pfil"].forEach(s=>$(s).addEventListener("input",renderP));["#cq","#cst","#crole"].forEach(s=>$(s).addEventListener("input",renderC));$("#sfil").addEventListener("input",renderS);
(async()=>{try{const r=await fetch("data.json");const rd=r.body.getReader();let got=0,chunks=[];for(;;){const {done,value}=await rd.read();if(done)break;chunks.push(value);got+=value.length;$("#prog").textContent=(got/1048576).toFixed(1)+" MB"}
 D=JSON.parse(new TextDecoder().decode(await new Blob(chunks).arrayBuffer()));$("#loading").remove();head();renderP();renderC();renderE();renderS();
 let t="projects";try{t=localStorage.getItem("pw-tab")||t}catch(e){}(document.querySelector(`nav button[data-t="${t}"]`)||document.querySelector("nav button")).click();}
 catch(e){$("#loading").textContent="Could not load data.json: "+e.message}})();
}
</script></body></html>"""
