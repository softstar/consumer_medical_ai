"""
consumer_medical_ai/api/main.py
FastAPI application entry point.
Mounts the API router and serves a single-page web UI at /ui.
"""
from __future__ import annotations
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from ..core.database import init_db
from ..core.auth import create_demo_user
from ..core.database import SessionLocal
from ..core.settings import get_settings
from .routes import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger   = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Consumer Medical AI...")
    init_db()
    with SessionLocal() as db:
        create_demo_user(db)
    yield
    logger.info("Shutdown complete.")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Open-source AI platform for medical billing analysis and insurance appeals.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api")


# ════════════════════════════════════════════════════════════════════════════
#  Single-Page Web UI  (self-contained HTML — no build step required)
# ════════════════════════════════════════════════════════════════════════════
UI_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Consumer Medical AI</title>
<style>
  :root{
    --navy:#0B2545;--teal:#0E7C7B;--gold:#B7791F;--slate:#374151;
    --mid:#6B7280;--light:#F3F4F6;--white:#fff;--red:#DC2626;--green:#059669;
  }
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:Segoe UI,system-ui,sans-serif;background:#F9FAFB;color:var(--slate);min-height:100vh}

  /* ── Header ── */
  header{background:var(--navy);color:var(--white);padding:0 28px;
         display:flex;align-items:center;justify-content:space-between;height:56px;
         border-bottom:3px solid var(--gold)}
  header .brand{font-size:18px;font-weight:700;letter-spacing:.5px}
  header .brand span{color:#93C5FD}
  header nav{display:flex;gap:6px}
  header nav button{background:none;border:1px solid rgba(255,255,255,.25);color:var(--white);
    padding:5px 14px;border-radius:6px;cursor:pointer;font-size:13px;transition:.15s}
  header nav button:hover,header nav button.active{background:rgba(255,255,255,.15)}
  #userBadge{font-size:12px;color:#93C5FD}

  /* ── Layout ── */
  #app{display:flex;min-height:calc(100vh - 56px)}
  aside{width:220px;background:var(--white);border-right:1px solid #E5E7EB;padding:16px 0;flex-shrink:0}
  aside a{display:flex;align-items:center;gap:10px;padding:9px 18px;color:var(--mid);
    text-decoration:none;font-size:14px;border-left:3px solid transparent;transition:.15s}
  aside a:hover,aside a.active{color:var(--navy);border-left-color:var(--teal);background:#F0FDF4}
  aside a .ico{font-size:17px}
  main{flex:1;padding:28px;overflow-y:auto}

  /* ── Cards & sections ── */
  .page{display:none}.page.active{display:block}
  h1{font-size:22px;font-weight:700;color:var(--navy);margin-bottom:20px}
  h2{font-size:16px;font-weight:600;color:var(--navy);margin-bottom:12px}
  .card{background:var(--white);border:1px solid #E5E7EB;border-radius:10px;
        padding:20px;margin-bottom:18px}
  .card-title{font-size:14px;font-weight:600;color:var(--mid);text-transform:uppercase;
               letter-spacing:.5px;margin-bottom:12px}

  /* ── Stats row ── */
  .stats{display:flex;gap:16px;flex-wrap:wrap;margin-bottom:20px}
  .stat{background:var(--white);border:1px solid #E5E7EB;border-radius:10px;padding:16px 20px;
        flex:1;min-width:140px}
  .stat .val{font-size:28px;font-weight:700;color:var(--navy)}
  .stat .lbl{font-size:12px;color:var(--mid);margin-top:4px}
  .stat.risk .val{color:var(--red)}
  .stat.savings .val{color:var(--green)}

  /* ── Upload zone ── */
  #dropZone{border:2px dashed #D1D5DB;border-radius:10px;padding:40px;text-align:center;
            cursor:pointer;transition:.2s;background:#FAFAFA}
  #dropZone:hover,#dropZone.dragover{border-color:var(--teal);background:#F0FDF4}
  #dropZone .icon{font-size:40px;margin-bottom:8px}
  #dropZone p{color:var(--mid);font-size:14px}
  #dropZone strong{color:var(--teal)}

  /* ── Bills table ── */
  table{width:100%;border-collapse:collapse;font-size:14px}
  th{text-align:left;padding:10px 12px;background:#F9FAFB;
     border-bottom:2px solid #E5E7EB;color:var(--mid);font-size:12px;text-transform:uppercase}
  td{padding:10px 12px;border-bottom:1px solid #F3F4F6;vertical-align:middle}
  tr:hover td{background:#FAFAFA}

  /* ── Status badges ── */
  .badge{display:inline-block;padding:3px 9px;border-radius:20px;font-size:11px;font-weight:600}
  .badge-pending{background:#FEF9C3;color:#92400E}
  .badge-processing{background:#DBEAFE;color:#1E40AF}
  .badge-analyzed{background:#D1FAE5;color:#065F46}
  .badge-error{background:#FEE2E2;color:#991B1B}

  /* ── Anomaly cards ── */
  .anomaly{border-left:4px solid var(--gold);padding:12px 16px;
           background:#FFFBEB;border-radius:0 8px 8px 0;margin-bottom:10px}
  .anomaly.high{border-left-color:var(--red);background:#FEF2F2}
  .anomaly .a-type{font-size:11px;font-weight:700;text-transform:uppercase;
                   color:var(--gold);margin-bottom:4px}
  .anomaly.high .a-type{color:var(--red)}
  .anomaly .a-title{font-weight:600;color:var(--navy);margin-bottom:4px}
  .anomaly .a-evidence{font-size:13px;color:var(--mid);line-height:1.5}

  /* ── Risk meter ── */
  .risk-bar{height:10px;border-radius:5px;background:#E5E7EB;overflow:hidden;margin:8px 0}
  .risk-fill{height:100%;border-radius:5px;transition:width .6s}

  /* ── Buttons ── */
  .btn{display:inline-flex;align-items:center;gap:6px;padding:8px 18px;border-radius:7px;
       font-size:14px;font-weight:500;cursor:pointer;border:none;transition:.15s}
  .btn-primary{background:var(--teal);color:var(--white)}
  .btn-primary:hover{background:#0A6665}
  .btn-outline{background:var(--white);color:var(--navy);border:1px solid #D1D5DB}
  .btn-outline:hover{background:var(--light)}
  .btn-danger{background:var(--red);color:var(--white)}
  .btn-sm{padding:5px 12px;font-size:12px}

  /* ── Forms ── */
  label{font-size:13px;font-weight:500;color:var(--slate);display:block;margin-bottom:4px}
  input,select{width:100%;padding:8px 11px;border:1px solid #D1D5DB;border-radius:7px;
               font-size:14px;outline:none;transition:.15s}
  input:focus,select:focus{border-color:var(--teal);box-shadow:0 0 0 3px rgba(14,124,123,.1)}
  .form-row{margin-bottom:14px}
  .form-row.half{display:grid;grid-template-columns:1fr 1fr;gap:12px}

  /* ── Auth overlay ── */
  #authOverlay{position:fixed;inset:0;background:rgba(0,0,0,.55);
               display:flex;align-items:center;justify-content:center;z-index:999}
  #authBox{background:var(--white);width:360px;border-radius:14px;overflow:hidden;
           box-shadow:0 20px 60px rgba(0,0,0,.2)}
  #authBox .auth-header{background:var(--navy);padding:24px;text-align:center}
  #authBox .auth-header h2{color:var(--white);font-size:20px;font-weight:700}
  #authBox .auth-header p{color:#93C5FD;font-size:13px;margin-top:4px}
  #authBox .auth-body{padding:24px}
  #authBox .auth-tabs{display:flex;gap:0;margin-bottom:20px}
  #authBox .auth-tabs button{flex:1;padding:8px;background:var(--light);border:none;
    cursor:pointer;font-size:14px;transition:.15s}
  #authBox .auth-tabs button.active{background:var(--teal);color:var(--white)}
  #authBox .auth-tabs button:first-child{border-radius:7px 0 0 7px}
  #authBox .auth-tabs button:last-child{border-radius:0 7px 7px 0}
  .err{color:var(--red);font-size:13px;margin-top:8px;display:none}

  /* ── Toast ── */
  #toast{position:fixed;bottom:24px;right:24px;background:var(--navy);color:var(--white);
         padding:12px 20px;border-radius:8px;font-size:14px;
         transform:translateY(80px);opacity:0;transition:.3s;z-index:9999;
         border-left:4px solid var(--teal)}
  #toast.show{transform:translateY(0);opacity:1}
  #toast.error{border-left-color:var(--red)}

  /* ── Spinner ── */
  .spin{display:inline-block;width:16px;height:16px;border:2px solid rgba(255,255,255,.3);
        border-top-color:var(--white);border-radius:50%;animation:spin .7s linear infinite}
  @keyframes spin{to{transform:rotate(360deg)}}

  /* ── Letter preview ── */
  #letterPreview{white-space:pre-wrap;font-family:Georgia,serif;font-size:13px;
    line-height:1.8;color:var(--slate);background:#FAFAFA;border:1px solid #E5E7EB;
    border-radius:8px;padding:20px;max-height:400px;overflow-y:auto}

  /* ── Empty states ── */
  .empty{text-align:center;padding:48px 20px;color:var(--mid)}
  .empty .ico{font-size:48px;margin-bottom:12px}
  .empty p{font-size:14px}

  /* ── Login hint ── */
  .hint{font-size:12px;color:var(--mid);margin-top:8px;text-align:center}
</style>
</head>
<body>

<!-- Auth Overlay -->
<div id="authOverlay">
  <div id="authBox">
    <div class="auth-header">
      <h2>🏥 Consumer Medical AI</h2>
      <p>Open-Source Patient Billing Intelligence</p>
    </div>
    <div class="auth-body">
      <div class="auth-tabs">
        <button class="active" onclick="showTab('login')">Login</button>
        <button onclick="showTab('register')">Register</button>
      </div>

      <!-- Login -->
      <div id="loginForm">
        <div class="form-row"><label>Email</label>
          <input id="loginEmail" type="email" placeholder="you@example.com"></div>
        <div class="form-row"><label>Password</label>
          <input id="loginPwd" type="password" placeholder="Password"></div>
        <button class="btn btn-primary" style="width:100%" onclick="doLogin()">Sign In</button>
        <p class="hint">Demo account: demo@consumermedicalai.local / demo1234</p>
        <div class="err" id="loginErr"></div>
      </div>

      <!-- Register -->
      <div id="registerForm" style="display:none">
        <div class="form-row"><label>Full Name</label>
          <input id="regName" type="text" placeholder="Your name"></div>
        <div class="form-row"><label>Email</label>
          <input id="regEmail" type="email" placeholder="you@example.com"></div>
        <div class="form-row"><label>Password (min 8 chars)</label>
          <input id="regPwd" type="password" placeholder="Password"></div>
        <button class="btn btn-primary" style="width:100%" onclick="doRegister()">Create Account</button>
        <div class="err" id="regErr"></div>
      </div>
    </div>
  </div>
</div>

<!-- App Shell -->
<header>
  <div class="brand">Consumer <span>Medical AI</span></div>
  <nav>
    <button onclick="showPage('dashboard')" id="nav-dashboard" class="active">Dashboard</button>
    <button onclick="showPage('upload')"    id="nav-upload">Upload Bill</button>
    <button onclick="showPage('bills')"     id="nav-bills">My Bills</button>
    <button onclick="showPage('letters')"   id="nav-letters">Letters</button>
  </nav>
  <div style="display:flex;align-items:center;gap:12px">
    <span id="userBadge"></span>
    <button class="btn btn-outline btn-sm" onclick="logout()" style="color:#fff;border-color:rgba(255,255,255,.3)">Logout</button>
  </div>
</header>

<div id="app">
  <aside>
    <a href="#" onclick="showPage('dashboard')" id="sb-dashboard" class="active"><span class="ico">📊</span>Dashboard</a>
    <a href="#" onclick="showPage('upload')"    id="sb-upload"><span class="ico">📤</span>Upload Bill</a>
    <a href="#" onclick="showPage('bills')"     id="sb-bills"><span class="ico">🧾</span>My Bills</a>
    <a href="#" onclick="showPage('analysis')"  id="sb-analysis"><span class="ico">🔍</span>Analysis</a>
    <a href="#" onclick="showPage('letters')"   id="sb-letters"><span class="ico">✉️</span>Letters</a>
    <a href="#" onclick="showPage('settings')"  id="sb-settings"><span class="ico">⚙️</span>Settings</a>
  </aside>

  <main>

    <!-- DASHBOARD -->
    <div id="page-dashboard" class="page active">
      <h1>Dashboard</h1>
      <div class="stats" id="dashStats">
        <div class="stat"><div class="val" id="ds-total">—</div><div class="lbl">Bills Uploaded</div></div>
        <div class="stat"><div class="val" id="ds-analyzed">—</div><div class="lbl">Analysed</div></div>
        <div class="stat savings"><div class="val" id="ds-savings">—</div><div class="lbl">Potential Savings</div></div>
        <div class="stat risk"><div class="val" id="ds-anomalies">—</div><div class="lbl">Issues Found</div></div>
      </div>
      <div class="card">
        <div class="card-title">Recent Bills</div>
        <div id="recentBills"><div class="empty"><div class="ico">📋</div><p>No bills uploaded yet.</p></div></div>
      </div>
      <div class="card" style="border-left:4px solid var(--teal)">
        <div class="card-title">Quick Start</div>
        <p style="font-size:14px;color:var(--mid);line-height:1.7">
          1️⃣  <strong>Upload</strong> a scanned medical bill (PDF or image).<br>
          2️⃣  Our AI will <strong>extract</strong> all charges and CPT codes automatically.<br>
          3️⃣  The system <strong>compares</strong> your charges to Medicare reference rates.<br>
          4️⃣  Generate a formal <strong>appeal letter</strong> citing specific errors and regulations.
        </p>
      </div>
    </div>

    <!-- UPLOAD -->
    <div id="page-upload" class="page">
      <h1>Upload Medical Bill</h1>
      <div class="card">
        <div id="dropZone" onclick="document.getElementById('fileInput').click()"
             ondragover="event.preventDefault();this.classList.add('dragover')"
             ondragleave="this.classList.remove('dragover')"
             ondrop="handleDrop(event)">
          <div class="icon">📄</div>
          <p><strong>Click to browse</strong> or drag & drop your bill here</p>
          <p style="margin-top:6px;font-size:12px">Supports: PDF, PNG, JPG, TIFF, BMP</p>
        </div>
        <input type="file" id="fileInput" style="display:none"
               accept=".pdf,.png,.jpg,.jpeg,.tiff,.tif,.bmp"
               onchange="handleFileSelect(this)">
        <div id="uploadStatus" style="margin-top:14px;display:none">
          <div style="display:flex;align-items:center;gap:10px">
            <div class="spin" style="border-color:rgba(14,124,123,.3);border-top-color:var(--teal)"></div>
            <span id="uploadMsg" style="font-size:14px;color:var(--mid)">Uploading…</span>
          </div>
          <div style="margin-top:8px;background:#E5E7EB;border-radius:4px;height:4px;overflow:hidden">
            <div id="uploadBar" style="width:0%;height:100%;background:var(--teal);transition:width .3s"></div>
          </div>
        </div>
      </div>
      <div class="card" id="uploadResult" style="display:none">
        <div class="card-title">Upload Complete</div>
        <p style="font-size:14px;color:var(--mid)" id="uploadResultMsg"></p>
        <div style="margin-top:12px;display:flex;gap:8px">
          <button class="btn btn-primary" onclick="showPage('bills')">View All Bills</button>
          <button class="btn btn-outline" onclick="resetUpload()">Upload Another</button>
        </div>
      </div>
    </div>

    <!-- BILLS LIST -->
    <div id="page-bills" class="page">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px">
        <h1 style="margin:0">My Bills</h1>
        <button class="btn btn-primary" onclick="showPage('upload')">+ Upload New Bill</button>
      </div>
      <div class="card" style="padding:0;overflow:hidden">
        <div id="billsTable"><div class="empty"><div class="ico">🧾</div><p>No bills yet.</p></div></div>
      </div>
    </div>

    <!-- ANALYSIS -->
    <div id="page-analysis" class="page">
      <h1>Bill Analysis</h1>
      <div id="analysisContent">
        <div class="empty"><div class="ico">🔍</div><p>Select a bill from My Bills to view its analysis.</p></div>
      </div>
    </div>

    <!-- LETTERS -->
    <div id="page-letters" class="page">
      <h1>Appeal Letters</h1>
      <div class="card" id="letterForm">
        <div class="card-title">Generate New Appeal Letter</div>
        <div class="form-row">
          <label>Select Bill</label>
          <select id="letterBillId"><option value="">— choose a bill —</option></select>
        </div>
        <div class="form-row half">
          <div>
            <label>Your Full Name</label>
            <input id="letterPatientName" type="text" placeholder="Jane Smith">
          </div>
          <div>
            <label>Letter Type</label>
            <select id="letterType">
              <option value="insurance_appeal">Insurance Appeal</option>
              <option value="provider_dispute">Provider Billing Dispute</option>
              <option value="no_surprises_act">No Surprises Act Dispute</option>
            </select>
          </div>
        </div>
        <div class="form-row">
          <label>Output Format</label>
          <select id="letterFmt">
            <option value="pdf">PDF</option>
            <option value="docx">Word Document (DOCX)</option>
          </select>
        </div>
        <button class="btn btn-primary" onclick="generateLetter()" id="genLetterBtn">
          ✉️ Generate Appeal Letter
        </button>
      </div>
      <div id="letterResult" style="display:none">
        <div class="card">
          <div class="card-title">Letter Ready</div>
          <div id="letterPreview"></div>
          <div style="margin-top:14px">
            <a id="letterDownloadLink" class="btn btn-primary">⬇ Download Letter</a>
          </div>
        </div>
      </div>
    </div>

    <!-- SETTINGS -->
    <div id="page-settings" class="page">
      <h1>Settings</h1>
      <div class="card">
        <div class="card-title">System Status</div>
        <div id="sysStatus"><p style="color:var(--mid);font-size:14px">Checking…</p></div>
      </div>
      <div class="card">
        <div class="card-title">Account</div>
        <div id="accountInfo"></div>
      </div>
    </div>

  </main>
</div>

<div id="toast"></div>

<script>
// ── State ───────────────────────────────────────────────────────────────────
const API = '';   // same origin
let token = localStorage.getItem('cmai_token') || '';
let bills = [];
let currentBillId = null;

// ── Boot ────────────────────────────────────────────────────────────────────
window.onload = async () => {
  if (token) {
    try { await loadUser(); hideAuth(); await loadDashboard(); }
    catch { token=''; localStorage.removeItem('cmai_token'); }
  }
};

// ── Auth helpers ────────────────────────────────────────────────────────────
function showTab(t) {
  document.getElementById('loginForm').style.display    = t==='login'    ? '' : 'none';
  document.getElementById('registerForm').style.display = t==='register' ? '' : 'none';
  document.querySelectorAll('.auth-tabs button').forEach((b,i)=>
    b.classList.toggle('active', (t==='login'&&i===0)||(t==='register'&&i===1)));
}
function hideAuth() { document.getElementById('authOverlay').style.display='none'; }

async function doLogin() {
  const email = document.getElementById('loginEmail').value;
  const pwd   = document.getElementById('loginPwd').value;
  const err   = document.getElementById('loginErr');
  err.style.display='none';
  try {
    const fd = new FormData();
    fd.append('username', email); fd.append('password', pwd);
    const r = await fetch(`${API}/api/auth/token`, {method:'POST', body:fd});
    if (!r.ok) throw new Error((await r.json()).detail || 'Login failed');
    const data = await r.json();
    token = data.access_token;
    localStorage.setItem('cmai_token', token);
    await loadUser(); hideAuth(); await loadDashboard();
  } catch(e) { err.textContent=e.message; err.style.display='block'; }
}

async function doRegister() {
  const err = document.getElementById('regErr');
  err.style.display='none';
  try {
    const r = await apiFetch('/api/auth/register','POST',{
      email:document.getElementById('regEmail').value,
      password:document.getElementById('regPwd').value,
      full_name:document.getElementById('regName').value,
    }, false);
    toast('Account created! Please log in.'); showTab('login');
  } catch(e) { err.textContent=e.message; err.style.display='block'; }
}

async function loadUser() {
  const u = await apiFetch('/api/auth/me');
  document.getElementById('userBadge').textContent = u.full_name || u.email;
  document.getElementById('accountInfo').innerHTML =
    `<p style="font-size:14px"><b>Name:</b> ${u.full_name||'—'}<br>
     <b>Email:</b> ${u.email}<br>
     <b>Account ID:</b> <code style="font-size:11px">${u.id}</code></p>`;
}

function logout() {
  token=''; localStorage.removeItem('cmai_token');
  location.reload();
}

// ── API fetch helper ────────────────────────────────────────────────────────
async function apiFetch(url, method='GET', body=null, auth=true) {
  const headers = {'Content-Type':'application/json'};
  if (auth && token) headers['Authorization'] = `Bearer ${token}`;
  const opts = {method, headers};
  if (body) opts.body = JSON.stringify(body);
  const r = await fetch(API+url, opts);
  if (!r.ok) {
    const err = await r.json().catch(()=>({detail:r.statusText}));
    throw new Error(err.detail || r.statusText);
  }
  return r.json();
}

// ── Navigation ──────────────────────────────────────────────────────────────
function showPage(name) {
  document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
  document.querySelectorAll('nav button').forEach(b=>b.classList.remove('active'));
  document.querySelectorAll('aside a').forEach(a=>a.classList.remove('active'));
  document.getElementById(`page-${name}`).classList.add('active');
  const nb = document.getElementById(`nav-${name}`);
  if (nb) nb.classList.add('active');
  const sb = document.getElementById(`sb-${name}`);
  if (sb) sb.classList.add('active');
  if (name==='bills') loadBills();
  if (name==='dashboard') loadDashboard();
  if (name==='letters') loadLetterBillSelect();
  if (name==='settings') loadSettings();
  return false;
}

// ── Dashboard ───────────────────────────────────────────────────────────────
async function loadDashboard() {
  try {
    bills = await apiFetch('/api/bills');
    const analyzed = bills.filter(b=>b.status==='analyzed');
    document.getElementById('ds-total').textContent = bills.length;
    document.getElementById('ds-analyzed').textContent = analyzed.length;

    let totalSavings=0, totalAnomalies=0;
    for (const b of analyzed) {
      const detail = await apiFetch(`/api/bills/${b.id}`);
      totalSavings   += detail.analysis?.potential_savings || 0;
      totalAnomalies += detail.analysis?.anomaly_count    || 0;
    }
    document.getElementById('ds-savings').textContent =
      '$'+totalSavings.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
    document.getElementById('ds-anomalies').textContent = totalAnomalies;

    const recent = bills.slice(0,5);
    document.getElementById('recentBills').innerHTML = recent.length ?
      `<table><thead><tr><th>Provider</th><th>Date</th><th>Amount</th><th>Status</th><th></th></tr></thead>
       <tbody>${recent.map(billRow).join('')}</tbody></table>` :
      `<div class="empty"><div class="ico">📋</div><p>No bills uploaded yet.</p></div>`;
  } catch(e) { console.error(e); }
}

// ── Bills ────────────────────────────────────────────────────────────────────
function billRow(b) {
  return `<tr>
    <td>${b.provider_name||'Unknown Provider'}</td>
    <td>${b.bill_date||'—'}</td>
    <td>$${(b.total_charged||0).toLocaleString()}</td>
    <td><span class="badge badge-${b.status}">${b.status}</span></td>
    <td><button class="btn btn-outline btn-sm" onclick="viewBill('${b.id}')">View</button>
        ${b.status==='analyzed'?`<button class="btn btn-primary btn-sm" onclick="startLetter('${b.id}')" style="margin-left:4px">Letter</button>`:''}
    </td></tr>`;
}

async function loadBills() {
  try {
    bills = await apiFetch('/api/bills');
    document.getElementById('billsTable').innerHTML = bills.length ?
      `<table><thead><tr><th>Filename</th><th>Provider</th><th>Date</th>
        <th>Charged</th><th>Patient Owes</th><th>Status</th><th>Actions</th></tr></thead>
       <tbody>${bills.map(b=>`<tr>
         <td style="font-size:12px;color:var(--mid)">${b.filename}</td>
         <td>${b.provider_name||'—'}</td>
         <td>${b.bill_date||'—'}</td>
         <td>$${(b.total_charged||0).toLocaleString()}</td>
         <td>$${(b.patient_owed||0).toLocaleString()}</td>
         <td><span class="badge badge-${b.status}">${b.status}</span></td>
         <td style="display:flex;gap:6px">
           <button class="btn btn-outline btn-sm" onclick="viewBill('${b.id}')">🔍 Analyse</button>
           ${b.status==='analyzed'?`<button class="btn btn-primary btn-sm" onclick="startLetter('${b.id}')">✉️ Letter</button>`:''}
           <button class="btn btn-danger btn-sm" onclick="deleteBill('${b.id}')">🗑</button>
         </td></tr>`).join('')}</tbody></table>` :
      `<div class="empty"><div class="ico">🧾</div><p>No bills uploaded yet.</p></div>`;
  } catch(e) { toast(e.message,'error'); }
}

async function viewBill(id) {
  currentBillId = id;
  showPage('analysis');
  const c = document.getElementById('analysisContent');
  c.innerHTML = `<p style="color:var(--mid);font-size:14px">Loading analysis…</p>`;
  try {
    const b = await apiFetch(`/api/bills/${id}`);
    const risk = b.analysis?.risk_score || 0;
    const riskColor = risk > .6 ? 'var(--red)' : risk > .3 ? 'var(--gold)' : 'var(--green)';
    const riskLabel = risk > .6 ? 'HIGH RISK' : risk > .3 ? 'MODERATE' : 'LOW RISK';

    c.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px">
        <h1 style="margin:0">${b.provider_name||'Unknown Provider'}</h1>
        <span class="badge" style="background:${riskColor}20;color:${riskColor};font-size:13px;padding:6px 14px">${riskLabel}</span>
      </div>

      <div class="stats">
        <div class="stat"><div class="val">$${(b.total_charged||0).toLocaleString()}</div><div class="lbl">Total Charged</div></div>
        <div class="stat"><div class="val">$${(b.total_covered||0).toLocaleString()}</div><div class="lbl">Insurance Covered</div></div>
        <div class="stat risk"><div class="val">$${(b.patient_owed||0).toLocaleString()}</div><div class="lbl">Patient Owes</div></div>
        <div class="stat savings"><div class="val">$${(b.analysis?.potential_savings||0).toLocaleString()}</div><div class="lbl">Potential Savings</div></div>
      </div>

      <div class="card">
        <div class="card-title">Risk Assessment</div>
        <div style="display:flex;align-items:center;gap:12px">
          <div style="flex:1">
            <div class="risk-bar"><div class="risk-fill" style="width:${(risk*100).toFixed(0)}%;background:${riskColor}"></div></div>
          </div>
          <div style="font-size:20px;font-weight:700;color:${riskColor}">${(risk*100).toFixed(0)}%</div>
        </div>
        <p style="font-size:13px;color:var(--mid);margin-top:10px">${b.analysis?.llm_explanation||b.analysis?.summary||'Analysis pending.'}</p>
      </div>

      ${b.anomalies?.length ? `
      <div class="card">
        <div class="card-title">⚠️ Billing Issues Detected (${b.anomalies.length})</div>
        ${b.anomalies.map(a=>`
          <div class="anomaly ${a.confidence>.7?'high':''}">
            <div class="a-type">${a.anomaly_type.replace('_',' ')} · ${(a.confidence*100).toFixed(0)}% confidence</div>
            <div class="a-title">CPT ${a.cpt_code} — ${a.description.substring(0,80)}</div>
            <div class="a-evidence">${a.evidence}</div>
            ${a.charged>0?`<div style="margin-top:6px;font-size:12px">
              Charged: <b>$${a.charged.toLocaleString()}</b>
              ${a.reference>0?` · Reference: <b>$${a.reference.toLocaleString()}</b> · Overage: <b>${a.overage_pct.toFixed(0)}%</b>`:''}
            </div>`:''}
          </div>`).join('')}
        <div style="margin-top:14px">
          <button class="btn btn-primary" onclick="startLetter('${b.id}')">✉️ Generate Appeal Letter</button>
        </div>
      </div>` : `
      <div class="card" style="border-left:4px solid var(--green)">
        <div class="card-title">✅ No Anomalies Detected</div>
        <p style="font-size:14px;color:var(--mid)">Charges appear consistent with Medicare and benchmark rates.</p>
      </div>`}

      ${b.line_items?.length ? `
      <div class="card">
        <div class="card-title">Line Items (${b.line_items.length})</div>
        <table>
          <thead><tr><th>CPT Code</th><th>Description</th><th>Charged</th><th>Medicare Rate</th><th>Flagged</th></tr></thead>
          <tbody>${b.line_items.map(li=>`<tr>
            <td><code>${li.cpt_code||'—'}</code></td>
            <td style="font-size:13px">${li.description.substring(0,60)||'—'}</td>
            <td>$${li.charged_amount.toLocaleString()}</td>
            <td>${li.medicare_rate>0?'$'+li.medicare_rate.toLocaleString():'—'}</td>
            <td>${li.is_flagged?'⚠️':'✓'}</td>
          </tr>`).join('')}</tbody>
        </table>
      </div>` : ''}
    `;
  } catch(e) { c.innerHTML=`<div class="empty"><p>Error loading analysis: ${e.message}</p></div>`; }
}

async function deleteBill(id) {
  if (!confirm('Delete this bill and all associated data?')) return;
  try {
    await fetch(`${API}/api/bills/${id}`,{method:'DELETE',headers:{Authorization:`Bearer ${token}`}});
    toast('Bill deleted'); loadBills();
  } catch(e) { toast(e.message,'error'); }
}

// ── Upload ────────────────────────────────────────────────────────────────
function handleDrop(e) {
  e.preventDefault();
  document.getElementById('dropZone').classList.remove('dragover');
  const file = e.dataTransfer.files[0];
  if (file) uploadFile(file);
}
function handleFileSelect(input) {
  if (input.files[0]) uploadFile(input.files[0]);
}
async function uploadFile(file) {
  const status = document.getElementById('uploadStatus');
  const bar    = document.getElementById('uploadBar');
  const msg    = document.getElementById('uploadMsg');
  const result = document.getElementById('uploadResult');
  status.style.display='block'; result.style.display='none';
  msg.textContent=`Uploading ${file.name}…`;

  // Animate progress bar
  let pct=0; const interval=setInterval(()=>{pct=Math.min(pct+5,85);bar.style.width=pct+'%'},200);

  try {
    const fd = new FormData(); fd.append('file',file);
    const r  = await fetch(`${API}/api/bills`,{method:'POST',headers:{Authorization:`Bearer ${token}`},body:fd});
    if (!r.ok) throw new Error((await r.json()).detail);
    const bill = await r.json();
    clearInterval(interval); bar.style.width='100%';
    msg.textContent='Processing bill with AI…';
    await pollBillStatus(bill.id, msg);
    status.style.display='none';
    document.getElementById('uploadResultMsg').innerHTML =
      `<b>${file.name}</b> uploaded and queued for analysis.<br>
       Bill ID: <code>${bill.id}</code><br>
       The AI is now extracting charges and running anomaly detection.`;
    result.style.display='block';
    toast('Bill uploaded successfully!');
  } catch(e) {
    clearInterval(interval); status.style.display='none';
    toast(e.message,'error');
  }
}
async function pollBillStatus(id, msgEl) {
  for (let i=0;i<30;i++) {
    await new Promise(r=>setTimeout(r,2000));
    try {
      const b = await apiFetch(`/api/bills/${id}`);
      if (b.status==='analyzed') { msgEl.textContent='Analysis complete!'; return; }
      if (b.status==='error')    { msgEl.textContent='Processing error.'; return; }
      msgEl.textContent=`Processing… (${b.status})`;
    } catch {}
  }
}
function resetUpload() {
  document.getElementById('uploadResult').style.display='none';
  document.getElementById('fileInput').value='';
}

// ── Letters ──────────────────────────────────────────────────────────────
async function loadLetterBillSelect() {
  const sel = document.getElementById('letterBillId');
  try {
    bills = await apiFetch('/api/bills');
    const analyzed = bills.filter(b=>b.status==='analyzed');
    sel.innerHTML = '<option value="">— choose a bill —</option>' +
      analyzed.map(b=>`<option value="${b.id}">${b.provider_name||'Bill'} — ${b.bill_date||'unknown date'} ($${(b.total_charged||0).toLocaleString()})</option>`).join('');
  } catch {}
}
function startLetter(billId) {
  showPage('letters');
  document.getElementById('letterBillId').value = billId;
}
async function generateLetter() {
  const btn  = document.getElementById('genLetterBtn');
  const bill = document.getElementById('letterBillId').value;
  const name = document.getElementById('letterPatientName').value;
  if (!bill) { toast('Please select a bill','error'); return; }
  if (!name) { toast('Please enter your name','error'); return; }

  btn.disabled=true; btn.innerHTML='<div class="spin"></div> Generating…';
  document.getElementById('letterResult').style.display='none';
  try {
    const letter = await apiFetch('/api/letters','POST',{
      bill_id:bill, patient_name:name,
      letter_type:document.getElementById('letterType').value,
      fmt:document.getElementById('letterFmt').value,
    });
    document.getElementById('letterPreview').textContent =
      letter.content?.substring(0,1200) + (letter.content?.length>1200?'\n\n[… continued in download …]':'');
    const dl = document.getElementById('letterDownloadLink');
    dl.href=`${API}/api/letters/${letter.id}/download?token=${token}`;
    dl.onclick=async(e)=>{
      e.preventDefault();
      const r=await fetch(`${API}/api/letters/${letter.id}/download`,{headers:{Authorization:`Bearer ${token}`}});
      const blob=await r.blob();
      const url=URL.createObjectURL(blob);
      const a=document.createElement('a');
      a.href=url; a.download=`appeal_letter.${document.getElementById('letterFmt').value}`;
      a.click();
    };
    document.getElementById('letterResult').style.display='block';
    toast('Appeal letter generated!');
  } catch(e) { toast(e.message,'error'); }
  finally { btn.disabled=false; btn.innerHTML='✉️ Generate Appeal Letter'; }
}

// ── Settings ─────────────────────────────────────────────────────────────
async function loadSettings() {
  try {
    const h = await apiFetch('/api/health');
    document.getElementById('sysStatus').innerHTML = `
      <table style="font-size:14px">
        <tr><td style="padding:6px 12px 6px 0;color:var(--mid)">API Status</td>
            <td><span class="badge badge-${h.status==='ok'?'analyzed':'error'}">${h.status}</span></td></tr>
        <tr><td style="padding:6px 12px 6px 0;color:var(--mid)">Version</td><td>${h.version}</td></tr>
        <tr><td style="padding:6px 12px 6px 0;color:var(--mid)">Database</td>
            <td><span class="badge badge-${h.db_ok?'analyzed':'error'}">${h.db_ok?'Connected':'Error'}</span></td></tr>
        <tr><td style="padding:6px 12px 6px 0;color:var(--mid)">Ollama LLM</td>
            <td><span class="badge badge-${h.ollama_ok?'analyzed':'pending'}">${h.ollama_ok?'Running':'Not detected'}</span></td></tr>
      </table>`;
  } catch {}
}

// ── Toast ─────────────────────────────────────────────────────────────────
function toast(msg, type='') {
  const t = document.getElementById('toast');
  t.textContent=msg; t.className='show'+(type?(' '+type):'');
  setTimeout(()=>t.classList.remove('show','error'),3500);
}
</script>
</body>
</html>"""


@app.get("/ui", response_class=HTMLResponse, include_in_schema=False)
@app.get("/ui/{path:path}", response_class=HTMLResponse, include_in_schema=False)
async def serve_ui():
    return HTMLResponse(content=UI_HTML)


@app.get("/", include_in_schema=False)
async def root():
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/ui")
