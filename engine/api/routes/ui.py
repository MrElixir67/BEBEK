"""Dashboard UI routes — DB-backed API + HTML pages."""

import json
import logging

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select

from engine.storage.database import async_session
from engine.storage.models import Domain, Evidence, ForensicEvidence
from engine.core.validation.stage_explainer import explain_all_stages

logger = logging.getLogger(__name__)

# JSON API router (mounted at /api/v1)
api = APIRouter(tags=["dashboard"])

# HTML page router (mounted at /)
html = APIRouter(tags=["ui"])


# ── DB-backed API ─────────────────────────────────────────────

@api.get("/stats")

async def get_stats():
    async with async_session() as session:
        total = await session.scalar(select(func.count(Domain.id)))
        gambling = await session.scalar(
            select(func.count(Domain.id)).where(Domain.status == "gambling")
        )
        not_gambling = await session.scalar(
            select(func.count(Domain.id)).where(Domain.status == "not_gambling")
        )
        pending = total - (gambling or 0) - (not_gambling or 0)
        return {
            "total": total or 0,
            "gambling": gambling or 0,
            "not_gambling": not_gambling or 0,
            "pending": pending if pending > 0 else 0,
            "status": "operational",
        }


@api.get("/domains")
async def list_domains(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    status: str = Query("", pattern="^(gambling|not_gambling|pending)?$"),
    search: str = Query(""),
):
    async with async_session() as session:
        base = select(Domain).order_by(Domain.first_seen.desc())
        count_base = select(func.count(Domain.id))

        if status:
            base = base.where(Domain.status == status)
            count_base = count_base.where(Domain.status == status)
        if search:
            base = base.where(Domain.url.ilike(f"%{search}%"))
            count_base = count_base.where(Domain.url.ilike(f"%{search}%"))

        total = await session.scalar(count_base)
        offset = (page - 1) * per_page
        rows = (await session.execute(base.offset(offset).limit(per_page))).scalars().all()

        results = []
        for d in rows:
            results.append({
                "id": d.id,
                "url": d.url,
                "status": d.status,
                "confidence_score": d.confidence_score,
                "first_seen": d.first_seen.isoformat() if d.first_seen else None,
                "processed_at": d.processed_at.isoformat() if d.processed_at else None,
                "operator_id": d.operator_id,
                "priority": d.priority,
            })

        return {
            "total": total or 0,
            "page": page,
            "per_page": per_page,
            "results": results,
        }


@api.get("/domains/{domain_id}")
async def get_domain(domain_id: int):
    async with async_session() as session:
        domain = await session.get(Domain, domain_id)
        if not domain:
            raise HTTPException(404, "Domain not found")

        # Evidence
        ev_rows = (await session.execute(
            select(Evidence).where(Evidence.domain_id == domain_id)
        )).scalars().all()

        # Forensic evidence
        fe_rows = (await session.execute(
            select(ForensicEvidence).where(ForensicEvidence.domain_id == domain_id)
        )).scalars().all()

        # Parse stages
        stages_data = []
        if domain.stages_result:
            try:
                stages_data = json.loads(domain.stages_result)
            except Exception:
                pass

        explanation = {}
        if stages_data:
            try:
                explanation = explain_all_stages(stages_data)
            except Exception:
                pass

        # Parse forensics
        forensics = {}
        if domain.forensics:
            try:
                forensics = json.loads(domain.forensics)
            except Exception:
                pass

        return {
            "id": domain.id,
            "url": domain.url,
            "status": domain.status,
            "confidence_score": domain.confidence_score,
            "priority": domain.priority,
            "first_seen": domain.first_seen.isoformat() if domain.first_seen else None,
            "processed_at": domain.processed_at.isoformat() if domain.processed_at else None,
            "last_active": domain.last_active.isoformat() if domain.last_active else None,
            "operator_id": domain.operator_id,
            "stages": [{
                "stage": s.get("stage"),
                "name": s.get("name"),
                "result": s.get("result"),
                "score": s.get("score"),
                "details": s.get("details", ""),
            } for s in stages_data],
            "explanation": explanation,
            "evidences": [{
                "id": e.id,
                "type": e.type,
                "path": e.path,
                "sha256": e.sha256,
                "captured_at": e.captured_at.isoformat() if e.captured_at else None,
            } for e in ev_rows],
            "forensic_evidences": [fe.to_dict() for fe in fe_rows],
            "forensics": forensics,
            "ai_report": domain.ai_report,
        }


# ── HTML Pages ────────────────────────────────────────────────

DASHBOARD_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#0f172a;color:#e2e8f0;min-height:100vh}
.nav{background:#1e293b;padding:16px 32px;display:flex;align-items:center;gap:24px;border-bottom:1px solid #334155}
.nav h1{font-size:20px;font-weight:700;background:linear-gradient(135deg,#22d3ee,#06b6d4);-webkit-background-clip:text;-webkit-text-fill-color:transparent}
.nav a{color:#94a3b8;text-decoration:none;font-size:14px;transition:color .2s}
.nav a:hover{color:#22d3ee}
.container{max-width:1400px;margin:0 auto;padding:24px 32px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin-bottom:24px}
.stat-card{background:#1e293b;border-radius:12px;padding:20px;border:1px solid #334155}
.stat-card .num{font-size:28px;font-weight:700;margin-top:4px}
.stat-card .label{font-size:13px;color:#94a3b8;text-transform:uppercase;letter-spacing:.5px}
.stat-card.green .num{color:#22c55e}
.stat-card.red .num{color:#ef4444}
.stat-card.cyan .num{color:#22d3ee}
.stat-card.yellow .num{color:#eab308}
.filters{display:flex;gap:12px;margin-bottom:16px;flex-wrap:wrap}
.filters input,.filters select{padding:10px 16px;border-radius:8px;border:1px solid #334155;background:#1e293b;color:#e2e8f0;font-size:14px}
.filters input{flex:1;min-width:200px}
.filters input:focus,.filters select:focus{outline:none;border-color:#22d3ee}
table{width:100%;border-collapse:collapse;background:#1e293b;border-radius:12px;overflow:hidden;border:1px solid #334155}
th{text-align:left;padding:12px 16px;font-size:12px;text-transform:uppercase;letter-spacing:.5px;color:#64748b;background:#1e293b;border-bottom:1px solid #334155}
td{padding:12px 16px;border-top:1px solid #1a2332;font-size:14px}
tr:hover{background:#263548}
.url-cell{max-width:400px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.status-gambling{color:#22c55e;font-weight:600}
.status-not_gambling{color:#94a3b8}
.status-pending{color:#eab308}
.pagination{display:flex;justify-content:center;gap:8px;margin-top:24px}
.pagination button{padding:8px 16px;border-radius:8px;border:1px solid #334155;background:#1e293b;color:#e2e8f0;cursor:pointer;font-size:14px}
.pagination button:hover{background:#334155;border-color:#22d3ee}
.pagination button.active{background:#22d3ee;color:#0f172a;border-color:#22d3ee;font-weight:600}
.pagination button:disabled{opacity:.4;cursor:default}
a{color:#22d3ee;text-decoration:none}
a:hover{text-decoration:underline}
.loading{text-align:center;padding:60px;color:#64748b;font-size:16px}
.toast{position:fixed;bottom:24px;right:24px;background:#22c55e;color:#052e16;padding:12px 20px;border-radius:8px;font-weight:600;font-size:14px;display:none;z-index:100}
.back{display:inline-block;margin-bottom:16px;color:#94a3b8;font-size:14px}
.back:hover{color:#22d3ee}
"""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="id">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BEBEK Dashboard</title>
<style>{CSS}</style>
</head><body>
<div class="nav"><h1>🦆 BEBEK</h1><a href="/">Dashboard</a><a href="/docs-page">Dokumentasi</a></div>
<div class="container">
  <div class="stats" id="stats"></div>
  <div class="filters">
    <input type="text" id="search" placeholder="Cari URL..." oninput="loadDomains()">
    <select id="filterStatus" onchange="loadDomains()">
      <option value="">Semua Status</option>
      <option value="gambling">JUDOL</option>
      <option value="not_gambling">BUKAN</option>
      <option value="pending">Pending</option>
    </select>
  </div>
  <table><thead><tr>
    <th>URL</th><th>Status</th><th>Confidence</th><th>Priority</th><th>Scanned</th><th>Detail</th>
  </tr></thead><tbody id="tbody"></tbody></table>
  <div class="pagination" id="pagination"></div>
</div>
<div class="toast" id="toast"></div>
<script>
let page=1,total=0;
async function loadDomains(){const q=document.getElementById('search').value,s=document.getElementById('filterStatus').value;
try{const r=await fetch('/api/v1/domains?page='+page+'&per_page=50&status='+s+'&search='+encodeURIComponent(q));if(!r.ok)throw await r.text();const d=await r.json();render(d)}catch(e){document.getElementById('tbody').innerHTML='<tr><td colspan="6" style="text-align:center;padding:40px;color:#ef4444">Gagal load: '+e.message+'</td></tr>'}}
function render(d){total=d.total;const tbody=document.getElementById('tbody');tbody.innerHTML='';d.results.forEach(r=>{const statusClass='status-'+r.status;const label=r.status==='gambling'?'JUDOL':r.status==='not_gambling'?'BUKAN':'Pending';const date=r.processed_at?new Date(r.processed_at).toLocaleDateString('id-ID',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}):'-';const pct=Math.round(r.confidence_score*100);const pctColor=pct>=50?'#22c55e':'#94a3b8';const pBar= '<div style="background:#1a2332;border-radius:4px;height:6px;width:80px;display:inline-block;vertical-align:middle;margin-right:6px"><div style="background:'+pctColor+';width:'+pct+'%;height:6px;border-radius:4px"></div></div>';tbody.innerHTML+='<tr><td class="url-cell" title="'+r.url+'">'+r.url+'</td><td class="'+statusClass+'">'+label+'</td><td>'+pBar+' '+pct+'%</td><td>'+r.priority+'</td><td>'+date+'</td><td><a href="/domain/'+r.id+'">Lihat →</a></td></tr>'});
renderPagination()}
function renderPagination(){const el=document.getElementById('pagination');const pages=Math.ceil(total/50);if(pages<=1){el.innerHTML='';return}let html='';html+='<button onclick="goPage('+(page-1)+')" '+(page<=1?'disabled':'')+'>←</button>';for(let i=Math.max(1,page-3);i<=Math.min(pages,page+3);i++)html+='<button onclick="goPage('+i+')" '+(i===page?'class="active"':'')+'>'+i+'</button>';html+='<button onclick="goPage('+(page+1)+')" '+(page>=pages?'disabled':'')+'>→</button>';el.innerHTML=html}
function goPage(p){page=p;loadDomains();window.scrollTo({top:0,behavior:'smooth'})}
async function loadStats(){try{const r=await fetch('/api/v1/stats');if(!r.ok)return;const d=await r.json();document.getElementById('stats').innerHTML=
'<div class="stat-card cyan"><div class="label">Total</div><div class="num">'+d.total+'</div></div>'+
'<div class="stat-card green"><div class="label">JUDOL</div><div class="num">'+d.gambling+'</div></div>'+
'<div class="stat-card red"><div class="label">BUKAN</div><div class="num">'+d.not_gambling+'</div></div>'+
'<div class="stat-card yellow"><div class="label">Pending</div><div class="num">'+d.pending+'</div></div>'}catch(e){}}
loadStats();loadDomains();
</script>
</body></html>"""


@html.get("/", response_class=HTMLResponse)
async def dashboard():
    return DASHBOARD_HTML.replace("{CSS}", DASHBOARD_CSS, 1)


DETAIL_CSS = DASHBOARD_CSS + """
.detail-header{background:#1e293b;border-radius:12px;padding:24px;border:1px solid #334155;margin-bottom:24px}
.detail-header .url{font-size:18px;font-weight:600;word-break:break-all}
.detail-header .meta{display:flex;gap:24px;margin-top:12px;flex-wrap:wrap;font-size:14px;color:#94a3b8}
.detail-header .meta span{display:flex;align-items:center;gap:6px}
.section{background:#1e293b;border-radius:12px;padding:24px;border:1px solid #334155;margin-bottom:24px}
.section h2{font-size:16px;font-weight:600;margin-bottom:16px;color:#22d3ee}
.stage-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.stage-card{background:#0f172a;border-radius:8px;padding:16px;border:1px solid #334155}
.stage-card .name{font-weight:600;font-size:14px}
.stage-card .score{font-size:24px;font-weight:700;margin-top:4px}
.stage-card .details{font-size:12px;color:#94a3b8;margin-top:8px;max-height:120px;overflow-y:auto}
.stage-pass .score{color:#22c55e}
.stage-fail .score{color:#ef4444}
.stage-skip .score{color:#64748b}
.section img{max-width:100%;border-radius:8px;border:1px solid #334155;max-height:500px}
.evidence-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}
.evidence-card{background:#0f172a;border-radius:8px;padding:12px;border:1px solid #334155;font-size:13px}
.evidence-card .key{color:#94a3b8;font-size:11px;text-transform:uppercase}
.evidence-card .val{color:#e2e8f0;word-break:break-all;font-family:monospace;font-size:13px}
.explanation{padding:16px;background:#0f172a;border-radius:8px;border:1px solid #334155;font-size:14px;line-height:1.6;white-space:pre-wrap}
.explanation strong{color:#22d3ee}
"""

DETAIL_HTML = """<!DOCTYPE html>
<html lang="id">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Detail - BEBEK</title>
<style>{CSS}</style>
</head><body>
<div class="nav"><h1>🦆 BEBEK</h1><a href="/">Dashboard</a><a href="/docs-page">Dokumentasi</a></div>
<div class="container">
  <a href="/" class="back">← Kembali ke Dashboard</a>
  <div id="content" class="loading">Memuat data...</div>
</div>
<script>
const id=location.pathname.split('/').pop();
async function load(){try{const r=await fetch('/api/v1/domains/'+id);if(!r.ok)throw 'Not found';const d=await r.json();render(d)}catch(e){document.getElementById('content').innerHTML='<div style="color:#ef4444;text-align:center;padding:40px">Domain tidak ditemukan</div>'}}
function render(d){
const statusColor=d.status==='gambling'?'#22c55e':d.status==='not_gambling'?'#94a3b8':'#eab308';
const statusLabel=d.status==='gambling'?'JUDOL':d.status==='not_gambling'?'BUKAN':'Pending';
const date=d.processed_at?new Date(d.processed_at).toLocaleString('id-ID'):'-';
const pct=Math.round(d.confidence_score*100);
let stagesHtml='';if(d.stages&&d.stages.length){stagesHtml='<div class="stage-grid">';d.stages.forEach(s=>{const cls=s.result==='PASS'?'stage-pass':s.result==='FAIL'?'stage-fail':'stage-skip';const scorePct=Math.round((s.score||0)*100);const name=s.name||'Stage '+s.stage;stagesHtml+='<div class="stage-card '+cls+'"><div class="name">'+name+'</div><div class="score">'+scorePct+'%</div><div class="details">'+(s.details||'').substring(0,200)+'</div></div>'});stagesHtml+='</div>'}else stagesHtml='<div style="color:#94a3b8">Belum ada data stage</div>';
let evidenceHtml='';if(d.evidences&&d.evidences.length){evidenceHtml='<div class="evidence-grid">';d.evidences.forEach(e=>{const imgTypes=['screenshot','image','jpg','jpeg','png','gif'];const isImage=imgTypes.some(t=>e.type.includes(t)||e.path.includes(t));if(isImage){const imgPath=e.path.replace(/\\\\/g,'/');evidenceHtml+='<div class="evidence-card"><div class="key">'+e.type+'</div><img src="/static/'+imgPath+'" alt="screenshot" loading="lazy"><div style="font-size:11px;color:#64748b;margin-top:4px">SHA256: '+e.sha256.substring(0,16)+'…</div></div>'}else{evidenceHtml+='<div class="evidence-card"><div class="key">'+e.type+'</div><div class="val">'+e.path+'</div></div>'}});evidenceHtml+='</div>'}else evidenceHtml='<div style="color:#94a3b8">Belum ada bukti</div>';
let forensicsHtml='';if(d.forensic_evidences&&d.forensic_evidences.length){forensicsHtml='<div class="evidence-grid">';d.forensic_evidences.forEach(f=>{const icon=f.evidence_type==='bank_account'?'🏦':f.evidence_type==='whatsapp'?'📱':f.evidence_type==='telegram'?'✈️':f.evidence_type==='email'?'📧':'🔍';forensicsHtml+='<div class="evidence-card"><div class="key">'+icon+' '+(f.label||f.evidence_type)+'</div><div class="val">'+f.value+'</div></div>'});forensicsHtml+='</div>'}else forensicsHtml='<div style="color:#94a3b8">Belum ada data forensik</div>';
let explanationHtml='';if(d.explanation&&d.explanation.summary){explanationHtml='<div class="explanation">'+d.explanation.summary+'</div>'}
document.getElementById('content').innerHTML=
'<div class="detail-header"><div class="url" style="color:'+statusColor+'">'+d.url+'</div><div class="meta"><span>Status: <b style="color:'+statusColor+'">'+statusLabel+'</b></span><span>Confidence: <b>'+pct+'%</b></span><span>Priority: '+d.priority+'</span><span>Scanned: '+date+'</span></div></div>'+
'<div class="section">'+explanationHtml+'</div>'+
'<div class="section"><h2>🎯 Stages</h2>'+stagesHtml+'</div>'+
'<div class="section"><h2>📸 Bukti</h2>'+evidenceHtml+'</div>'+
'<div class="section"><h2>🔍 Forensik</h2>'+forensicsHtml+'</div>'}
load();
</script>
</body></html>"""


@html.get("/domain/{domain_id}", response_class=HTMLResponse)
async def detail_page(domain_id: int):
    return DETAIL_HTML.replace("{CSS}", DETAIL_CSS, 1)


DOCS_CSS = DASHBOARD_CSS + """
.docs-section{background:#1e293b;border-radius:12px;padding:24px;border:1px solid #334155;margin-bottom:24px}
.docs-section h2{font-size:18px;font-weight:600;color:#22d3ee;margin-bottom:12px}
.docs-section h3{font-size:15px;font-weight:600;color:#e2e8f0;margin-top:20px;margin-bottom:8px}
.docs-section p,.docs-section li{font-size:14px;line-height:1.7;color:#94a3b8;margin-bottom:8px}
.docs-section code{background:#0f172a;padding:2px 6px;border-radius:4px;font-size:13px;color:#22d3ee;font-family:'Courier New',monospace}
.docs-section pre{background:#0f172a;padding:16px;border-radius:8px;border:1px solid #334155;overflow-x:auto;font-size:13px;line-height:1.5;margin:12px 0;color:#e2e8f0}
.docs-section ul{padding-left:24px}
.docs-section li{margin-bottom:4px}
"""

DOCS_HTML = """<!DOCTYPE html>
<html lang="id">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dokumentasi - BEBEK</title>
<style>{CSS}</style>
</head><body>
<div class="nav"><h1>🦆 BEBEK</h1><a href="/">Dashboard</a><a href="/docs-page">Dokumentasi</a></div>
<div class="container">
<h1 style="font-size:24px;margin-bottom:24px">📖 Dokumentasi BEBEK</h1>

<div class="docs-section">
<h2>Apa itu BEBEK?</h2>
<p><b>BEBEK</b> (Basmi Ekosistem Bandar Elektronik Kriminal) adalah sistem OSINT + Automated Reporting untuk mendeteksi dan mendokumentasikan website judi online di Indonesia.</p>
<p>Sistem berjalan secara <b>autonomous</b> 24/7: mencari domain baru, memindai, mengekstrak bukti forensik, dan terus belajar dari data yang dikumpulkan.</p>
</div>

<div class="docs-section">
<h2>Arsitektur</h2>
<p>BEBEK menggunakan 8 stage validation engine + forensics extraction:</p>
<table><thead><tr><th>Stage</th><th>Nama</th><th>Fungsi</th></tr></thead><tbody>
<tr><td>0</td><td>Normalisasi</td><td>Canonical URL, www/non-www, trailing slash</td></tr>
<tr><td>1</td><td>Quick Filter</td><td>Regex keyword + URL pattern + TLD blacklist</td></tr>
<tr><td>2</td><td>Cloaking Detection</td><td>UA normal vs Googlebot, IP Indo vs luar</td></tr>
<tr><td>3</td><td>Content Analysis</td><td>DOM parsing, keyword density, rule fallback</td></tr>
<tr><td>4</td><td>Link Graph</td><td>Affiliate ID pattern, referral chain</td></tr>
<tr><td>5</td><td>ML Classifier</td><td>TF-IDF + Logistic Regression (local, zero API)</td></tr>
<tr><td>6</td><td>Visual Analysis</td><td>Playwright screenshot + local visual ML</td></tr>
<tr><td>7</td><td>AI Verifier</td><td>Stage 7 — final rule-based verification</td></tr>
<tr><td>8</td><td>Forensics</td><td>Regex: bank, WA, Telegram, email, e-wallet, deposit</td></tr>
</tbody></table>
<p><i>Stage 8 adalah 0% weight — murni ekstraksi bukti, tidak mempengaruhi confidence.</i></p>
</div>

<div class="docs-section">
<h2>Confidence → Action</h2>
<ul>
<li><b>≥ 50%</b>: GAMBLING — disimpan, diekstrak forensiknya, masuk training data</li>
<li><b>&lt; 50%</b>: NOT_GAMBLING — tidak ada action lanjutan</li>
</ul>
</div>

<div class="docs-section">
<h2>Discovery Sources</h2>
<table><thead><tr><th>Sumber</th><th>Cara Kerja</th></tr></thead><tbody>
<tr><td>crt.sh</td><td>Domain terkait dari sertifikat SSL/TLS</td></tr>
<tr><td>Keyword Gen</td><td>Variasi kata kunci judi × prefix/suffix × TLD</td></tr>
<tr><td>SearXNG</td><td>Self-hosted search engine — 18 keyword judi Indonesia</td></tr>
<tr><td>DNS Neighbor</td><td>Domain satu IP (via DoH resolution)</td></tr>
</tbody></table>
</div>

<div class="docs-section">
<h2>CLI Commands</h2>
<table><thead><tr><th>Command</th><th>Deskripsi</th></tr></thead><tbody>
<tr><td><code>python -m engine scan --url &lt;url&gt;</code></td><td>Scan 1 URL secara manual</td></tr>
<tr><td><code>python -m engine run</code></td><td>Jalankan autonomous loop (discover → scan → learn → repeat)</td></tr>
<tr><td><code>python -m engine force retrain</code></td><td>Paksa retrain ML + visual classifier</td></tr>
<tr><td><code>python -m engine force rescan --id N</code></td><td>Rescan domain by ID</td></tr>
<tr><td><code>python -m engine serve</code></td><td>Start FastAPI server (ini!)</td></tr>
<tr><td><code>python -m engine forensics extract --domain-id N</code></td><td>Ekstrak bukti forensik</td></tr>
</tbody></table>
</div>

<div class="docs-section">
<h2>Auto-Learning</h2>
<p>BEBEK terus belajar dari hasil scanning:</p>
<ul>
<li>Setiap domain GAMBLING disimpan ke CSV training data</li>
<li>Screenshot diklasifikasikan dan disimpan ke folder training</li>
<li>Setelah 10 sampel baru → auto-retrain ML + Visual classifier</li>
<li>Model disimpan di <code>data/models/</code></li>
</ul>
</div>

<div class="docs-section">
<h2>API Endpoints</h2>
<pre>GET  /api/v1/stats         — Statistik agregat
GET  /api/v1/domains       — Daftar domain (pagination, filter)
GET  /api/v1/domains/{id}  — Detail domain + stages + bukti
GET  /health                — Health check</pre>
</div>

<div class="docs-section">
<h2>Teknologi</h2>
<p>Python (FastAPI, SQLAlchemy, scikit-learn, Playwright), PostgreSQL, Redis, SearXNG, Docker.</p>
<p><b>Lisensi:</b> GNU GPL v3</p>
</div>

</div></body></html>"""


@html.get("/docs-page", response_class=HTMLResponse)
async def documentation():
    return DOCS_HTML.replace("{CSS}", DOCS_CSS, 1)
