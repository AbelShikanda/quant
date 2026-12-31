"""Dedicated presentation pages backed by existing read-only v1 APIs.

These pages are additive surfaces over the deterministic dashboard. They never
import MT5 or execution modules and never add execution authority. Every value
rendered by their JavaScript comes from an API response; missing data is shown
as PENDING / UNAVAILABLE / NOT CONFIGURED with a reason.
"""

from __future__ import annotations

import html
from typing import Any

from .live_dashboard_ui import _CSS, _SIDEBAR_JS, _sidebar_html
from .live_trading_ui import LT_CSS, THEME_BOOT, THEME_CSS, TRADE_HISTORY_CSS, TRADE_HISTORY_JS, build_trade_history_body

WORKSPACE_CSS = """
.workspace-page{width:min(1640px,calc(100% - 32px));margin:14px auto 26px;display:flex;flex-direction:column;gap:14px}
.ws-panel{padding:18px 20px}
.ws-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap}
.ws-kicker{margin:0 0 4px;color:#22d3ee;font-size:10px;font-weight:800;letter-spacing:.14em;text-transform:uppercase}
.ws-title{margin:0;font-size:24px;letter-spacing:-.02em;font-weight:800}
.ws-sub{margin:6px 0 0;color:#91a3b8;font-size:12.5px;max-width:840px;line-height:1.55}
.ws-badges{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.ws-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px}
.ws-card{background:linear-gradient(160deg,rgba(15,22,33,.92),rgba(8,12,19,.94));border:1px solid rgba(148,163,184,.14);border-radius:16px;padding:14px 15px;min-width:0;box-shadow:0 12px 28px rgba(0,0,0,.18)}
.ws-card h3{margin:0 0 6px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#93a6bb;font-weight:800}
.ws-card p{margin:4px 0;color:#cbd5e1;font-size:12.5px;line-height:1.55;overflow-wrap:anywhere}
.ws-value{font-size:22px;font-weight:800;letter-spacing:-.02em;color:#f1f5f9;margin:4px 0}
.ws-kv{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:5px 10px;font-size:12px;margin:7px 0 0}
.ws-kv dt{color:#8093a8;overflow-wrap:anywhere}.ws-kv dd{margin:0;color:#dbe5f0;text-align:right;overflow-wrap:anywhere}
.ws-pre{margin:8px 0 0;padding:10px 12px;border:1px solid rgba(148,163,184,.12);background:rgba(2,6,12,.55);border-radius:10px;color:#cbd5e1;font-size:11px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto}
.ws-note{margin:0;font-size:11.5px;color:#8093a8;line-height:1.55}
.ws-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;align-items:center}
.ws-list{list-style:none;margin:8px 0 0;padding:0;display:flex;flex-direction:column;gap:6px}
.ws-list li{border:1px solid rgba(148,163,184,.12);border-radius:10px;padding:8px 10px;background:rgba(8,13,21,.65);font-size:12px;color:#cbd5e1;overflow-wrap:anywhere}
.ws-table{width:100%;border-collapse:collapse;margin-top:8px;font-size:12px}
.ws-table th,.ws-table td{padding:7px 8px;border-bottom:1px solid rgba(148,163,184,.12);text-align:left;vertical-align:top;overflow-wrap:anywhere}
.ws-table th{color:#8093a8;font-size:10px;text-transform:uppercase;letter-spacing:.08em}
.ws-banner{margin:0;padding:11px 13px;border-radius:12px;border:1px solid rgba(148,163,184,.16);background:rgba(8,13,21,.65);color:#cbd5e1;font-size:12.5px;line-height:1.5}
.ws-banner.warn{border-color:rgba(245,158,11,.35);background:rgba(245,158,11,.07);color:#fde68a}
.ws-banner.error{border-color:rgba(239,68,68,.35);background:rgba(239,68,68,.07);color:#fecaca}
.ws-banner.ok{border-color:rgba(34,197,94,.35);background:rgba(34,197,94,.06);color:#86efac}
.ws-banner.ai{border-color:rgba(168,85,247,.32);background:rgba(168,85,247,.07);color:#e9d5ff}
.ws-pill{display:inline-block;border:1px solid rgba(148,163,184,.22);border-radius:999px;padding:2px 8px;font-size:10px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#9fb0c5}
.ws-pill.ok{color:#86efac;border-color:rgba(34,197,94,.4)}.ws-pill.warn{color:#fde68a;border-color:rgba(245,158,11,.4)}.ws-pill.error{color:#fca5a5;border-color:rgba(239,68,68,.4)}.ws-pill.ai{color:#d8b4fe;border-color:rgba(168,85,247,.4)}
@media (max-width:1100px){.workspace-page{width:calc(100% - 24px)}}
@media (max-width:700px){.ws-panel{padding:14px}.ws-title{font-size:20px}.ws-grid{grid-template-columns:1fr}}
"""

BASE_JS = r"""
function wsEl(id) { return document.getElementById(id); }
function wsText(id, value) { var el = wsEl(id); if (el) { el.textContent = value == null ? '' : String(value); } }
function wsTone(id, tone) { var el = wsEl(id); if (el) { el.className = 'intel-chip tone-' + (tone || 'neutral'); } }
function wsMoney(value) { if (value == null || isNaN(Number(value))) { return '\u2014'; } return Number(value).toFixed(2); }
function wsPct(value) { if (value == null || isNaN(Number(value))) { return '\u2014'; } return (Number(value) * 100).toFixed(1) + '%'; }
function wsJson(value) { try { return JSON.stringify(value, null, 2); } catch (e) { return String(value); } }
function wsFetch(path, options) {
  return fetch(path, options || { cache: 'no-store', credentials: 'same-origin', headers: { Accept: 'application/json' } })
    .then(function (response) {
      return response.json().then(function (body) {
        if (!response.ok || !body || body.ok === false) {
          throw new Error((body && body.error && body.error.message) || ('HTTP ' + response.status));
        }
        return body.data != null ? body.data : body;
      });
    });
}
function wsSetRows(tbodyId, rows) {
  var el = wsEl(tbodyId); if (!el) { return; }
  while (el.firstChild) { el.removeChild(el.firstChild); }
  if (!rows.length) {
    var tr = document.createElement('tr'); var td = document.createElement('td');
    td.colSpan = 4; td.textContent = 'No rows recorded.'; tr.appendChild(td); el.appendChild(tr); return;
  }
  rows.forEach(function (cells) {
    var tr = document.createElement('tr');
    cells.forEach(function (value) { var td = document.createElement('td'); td.textContent = value == null ? '\u2014' : String(value); tr.appendChild(td); });
    el.appendChild(tr);
  });
}
function wsEsc(value) {
  return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
    return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
  });
}
function wsHuman(key) {
  var raw = String(key == null ? '' : key);
  if (!/[_-]/.test(raw) && !/[a-z][A-Z]/.test(raw)) { return raw; }
  var words = raw.replace(/[_-]+/g, ' ').replace(/([a-z0-9])([A-Z])/g, '$1 $2').toLowerCase().split(/\s+/);
  var acronyms = { api: 'API', ai: 'AI', url: 'URL', utc: 'UTC', id: 'ID', cot: 'COT', etf: 'ETF', pnl: 'P&L', usd: 'USD', h4: 'H4', m15: 'M15', atr: 'ATR' };
  return words.map(function (w, index) {
    var core = w.replace(/[^a-z0-9]/g, '');
    if (acronyms[core]) { return w.replace(new RegExp(core, 'i'), acronyms[core]); }
    if (index === 0) { return w.charAt(0).toUpperCase() + w.slice(1); }
    return w;
  }).join(' ');
}
function wsHorizon(bars) {
  if (bars == null) { return 'UNAVAILABLE'; }
  if (Number(bars) === 1) { return '15m'; }
  if (Number(bars) === 4) { return '1h'; }
  if (Number(bars) === 16) { return '4h'; }
  return 'h' + String(bars);
}
function wsTime(value) {
  if (value == null || value === '') { return 'UNAVAILABLE'; }
  var d = new Date(value);
  if (isNaN(d.getTime())) { return String(value); }
  function p2(n) { return n < 10 ? '0' + n : '' + n; }
  return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate()) + ' ' + p2(d.getHours()) + ':' + p2(d.getMinutes()) + ' local';
}
function wsFactCell(value, kind) {
  if (value == null || value === '') { return '<span class="ws-muted">UNAVAILABLE</span>'; }
  if (kind === 'kill') {
    var engaged = value === true;
    return '<span class="ws-flag ' + (engaged ? 'bad' : 'ok') + '">' + (engaged ? 'ENGAGED' : 'OFF') + '</span>';
  }
  if (kind === 'bool-inv' || typeof value === 'boolean') {
    var yes = value === true;
    var good = kind === 'bool-inv' ? !yes : yes;
    return '<span class="ws-flag ' + (good ? 'ok' : 'bad') + '">' + (yes ? 'YES' : 'NO') + '</span>';
  }
  if (Array.isArray(value)) {
    if (!value.length) { return '<span class="ws-muted">none</span>'; }
    return '<span class="ws-chip-row">' + value.map(function (v) { return '<span class="ws-chip">' + wsEsc(v) + '</span>'; }).join('') + '</span>';
  }
  if (typeof value === 'object') { return '<code class="ws-inline-json">' + wsEsc(JSON.stringify(value)) + '</code>'; }
  return wsEsc(String(value));
}
function wsFacts(id, rows) {
  var el = wsEl(id); if (!el) { return; }
  var html = '<dl class="ws-kv">';
  (rows || []).forEach(function (row) {
    html += '<dt>' + wsEsc(wsHuman(row[0])) + '</dt><dd>' + wsFactCell(row[1], row[2]) + '</dd>';
  });
  html += '</dl>';
  el.innerHTML = html;
}
function wsFactsGroups(id, groups) {
  var el = wsEl(id); if (!el) { return; }
  var html = '';
  (groups || []).forEach(function (group) {
    html += '<div class="ws-fact-group"><div class="ws-group-title">' + wsEsc(group.title || '') + '</div><dl class="ws-kv">';
    (group.rows || []).forEach(function (row) {
      html += '<dt>' + wsEsc(wsHuman(row[0])) + '</dt><dd>' + wsFactCell(row[1], row[2]) + '</dd>';
    });
    html += '</dl></div>';
  });
  el.innerHTML = html;
}
function wsLoadVersion() {
  wsFetch('/api/v1/system/versions').then(function (data) {
    var app = (data && data.application) || 'unknown';
    var build = (data && data.build && data.build.id) || 'unstamped';
    wsText('wsVersionChip', 'v' + app + ' · ' + build);
  }).catch(function () { wsText('wsVersionChip', 'version unavailable'); });
}
"""


def _shell(active: str, title: str, kicker: str, subtitle: str, body: str, script: str) -> str:
    safe_title = html.escape(title)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#05070c">
<meta name="color-scheme" content="dark">
<meta name="description" content="Quantment Gold Bot - {safe_title}">
<title>Quantment · Gold Bot — {safe_title}</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" type="image/png" sizes="192x192" href="/assets/icon-192.png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<script>{THEME_BOOT}</script>
<style>{_CSS}{WORKSPACE_CSS}{THEME_CSS}</style>
</head>
<body>
{_sidebar_html(active, main=False)}
<header class="state-strip" role="banner">
  <div class="brand">
    <span class="logo"></span>
    <div class="brand-text">
      <h1>GOLD BOT <span class="brand-quant">QUANTMENT</span></h1>
      <p>{html.escape(kicker)} · {safe_title}</p>
    </div>
  </div>
  <div class="controls">
    <span class="chip chip-neutral" title="Application version and build"><span class="chip-label">VER</span><span id="wsVersionChip" class="chip-value">…</span></span>
    <a class="btn btn-primary" href="/">← Live Desk</a>
  </div>
</header>
<main class="workspace-page">
  <section class="panel ws-panel" aria-labelledby="wsHeading">
    <div class="ws-head">
      <div>
        <p class="ws-kicker">{html.escape(kicker)}</p>
        <h2 class="ws-title" id="wsHeading">{safe_title}</h2>
        <p class="ws-sub">{html.escape(subtitle)}</p>
      </div>
      <div class="ws-badges"><span class="intel-chip tone-gold">ADVISORY / READ ONLY</span><span class="intel-chip tone-red">AI CANNOT EXECUTE</span></div>
    </div>
  </section>
  {body}
</main>
<footer class="footer"><span>QUANTMENT · GOLD BOT · {safe_title} · read-only surface · loopback only · no MT5 import</span><span>The deterministic engine remains the sole execution authority. Missing data is never invented.</span></footer>
<script>
{BASE_JS}
{script}
{_SIDEBAR_JS}
</script>
</body>
</html>"""


MARKET_ANALYSIS_CSS = r"""
.lt-ma-summary{margin:12px 0 6px;font-size:14px;line-height:1.6;color:var(--lt-text);white-space:pre-wrap;overflow-wrap:anywhere}
.lt-ma-boundary{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:12px;padding-top:12px;border-top:1px solid var(--lt-border)}
.lt-ma-kv{margin-top:10px;min-width:0}
.lt-page .ws-kv{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.25fr);gap:0 12px;margin:0;font-size:11.5px}
.lt-page .ws-kv dt{color:var(--lt-muted);padding:7px 0;border-bottom:1px solid color-mix(in srgb,var(--lt-border) 60%,transparent);overflow-wrap:anywhere;font-weight:500}
.lt-page .ws-kv dd{margin:0;color:var(--lt-text);padding:7px 0;border-bottom:1px solid color-mix(in srgb,var(--lt-border) 60%,transparent);text-align:right;overflow-wrap:anywhere;font-weight:600;font-variant-numeric:tabular-nums}
.lt-grid-2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.lt-ma-json{margin:10px 0 0;padding:11px 12px;border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-inset);color:var(--lt-text);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:10.5px;line-height:1.55;white-space:pre-wrap;overflow:auto;max-height:220px}
.lt-ma-hero .lt-card-title{font-size:17px}
.lt-quick-links{display:flex;flex-direction:column;gap:8px;margin-top:12px}
.lt-quick-links a{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:9px 11px;border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-surface);color:var(--lt-text);text-decoration:none;font-size:11px;font-weight:600}
.lt-quick-links a:hover{border-color:var(--lt-accent);color:var(--lt-accent2)}
@media (max-width:900px){.lt-grid-2{grid-template-columns:1fr}}
"""


def _render_intelligence() -> str:
    topbar = """<header class="lt-topbar" role="banner">
  <div class="lt-topbar-left">
    <h1 class="lt-title">Market Analysis</h1>
    <p class="lt-subtitle">Market Intelligence · observed data · deterministic features · advisory AI interpretation</p>
  </div>
  <div class="lt-topbar-mid" aria-label="Page status">
    <span class="lt-chip lt-chip-demo">XAUUSD · SPOT GOLD</span>
    <span class="lt-chip">OBSERVED DATA</span>
    <span class="intel-chip tone-gold">ADVISORY / READ ONLY</span>
    <span class="intel-chip tone-red">AI CANNOT EXECUTE</span>
    <span class="lt-updated">BUILD <b id="wsVersionChip">—</b></span>
  </div>
  <div class="lt-topbar-right controls">
    <a class="btn btn-primary" href="/live-trading">Live Trading</a>
    <a class="btn btn-ghost" href="/">Dashboard</a>
  </div>
</header>"""

    main = """<div class="lt-shell lt-ma-shell">
<main class="lt-main" id="mainWorkspace">
  <a class="skip-link" href="#mainWorkspace">Skip to main content</a>
  <section class="lt-card lt-ma-hero" aria-label="AI commentary">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Model interpretation — advisory AI</p>
        <h2 class="lt-card-title">AI Market Intelligence</h2>
      </div>
      <span class="intel-chip tone-neutral" id="wsIntelStatus">PENDING</span>
    </div>
    <p class="lt-ma-summary" id="wsIntelSummary">PENDING — loading the latest advisory assessment.</p>
    <p class="lt-meta" id="wsIntelMeta">No assessment presented as live until loaded; expired or failed requests stay honest.</p>
    <div class="lt-ma-boundary">
      <span class="intel-chip tone-gold">ADVISORY ONLY</span>
      <span class="intel-chip tone-red">AI CANNOT EXECUTE</span>
      <span class="lt-meta" style="margin:0">AI output is commentary only; the deterministic engine owns entries, exits, sizing and risk.</span>
    </div>
  </section>

  <section class="lt-card" aria-label="Market overview">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Observed data</p>
        <h2 class="lt-card-title">Market Overview <span class="lt-instrument-tag">OBSERVED</span></h2>
        <p class="lt-card-sub">Raw persisted market facts from the latest read-only snapshot. Never estimated or forward-filled.</p>
      </div>
    </div>
    <div class="lt-ma-kv" id="wsMarketOverview"><p class="lt-meta">PENDING</p></div>
  </section>

  <section class="lt-card" aria-label="Multi-timeframe structure">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Structure</p>
        <h2 class="lt-card-title">Multi-Timeframe Structure</h2>
        <p class="lt-card-sub">M15 execution and H4 context are collected in v1. Higher or lower timeframes that are not collected stay UNAVAILABLE.</p>
      </div>
    </div>
    <div class="lt-ma-kv" id="wsStructure"><p class="lt-meta">PENDING</p></div>
  </section>

  <div class="lt-grid-2">
    <section class="lt-card" aria-label="Macro environment">
      <div class="lt-card-head">
        <div>
          <p class="lt-eyebrow">Deterministic features</p>
          <h2 class="lt-card-title">Macro Environment</h2>
          <p class="lt-card-sub">Gold macro backdrop — what to consider. Stale or missing inputs are called out explicitly.</p>
        </div>
      </div>
      <div class="lt-ma-kv" id="wsMacro"><p class="lt-meta">PENDING</p></div>
    </section>
    <section class="lt-card" aria-label="Volatility and data quality">
      <div class="lt-card-head">
        <div>
          <p class="lt-eyebrow">Risk inputs</p>
          <h2 class="lt-card-title">Volatility &amp; Data Quality</h2>
          <p class="lt-card-sub">ATR, technical validity and raw data-quality flags from the persisted feature snapshot.</p>
        </div>
      </div>
      <div class="lt-ma-kv" id="wsVolatility"><p class="lt-meta">PENDING</p></div>
    </section>
  </div>
</main>

<aside class="lt-rail" aria-label="Analysis context">
  <section class="lt-rail-card" aria-label="Market regime and AI factors">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Market Regime / AI Factors</h2>
      <span class="intel-chip tone-gold">ADVISORY</span>
    </div>
    <div class="lt-ma-kv" id="wsRegime"><p class="lt-meta">PENDING</p></div>
  </section>

  <section class="lt-rail-card" aria-label="Conflicting evidence">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Conflicting Evidence</h2>
      <span class="intel-chip tone-neutral">NO HIDDEN SCORE</span>
    </div>
    <p class="lt-card-sub" id="wsConflicts">PENDING</p>
  </section>

  <section class="lt-rail-card" aria-label="Source provenance">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Source Provenance</h2>
      <span class="intel-chip tone-neutral">POINT-IN-TIME</span>
    </div>
    <div class="ws-facts" id="wsProvenance"><p class="lt-meta">PENDING</p></div>
    <details class="ws-details">
      <summary>Raw JSON</summary>
      <pre class="ws-json" id="wsProvenanceRaw">PENDING</pre>
    </details>
  </section>

  <section class="lt-rail-card" aria-label="Unavailable sources">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Unavailable Sources</h2>
      <span class="intel-chip tone-amber">HONEST GAPS</span>
    </div>
    <p class="lt-card-sub" id="wsUnavailable">PENDING</p>
  </section>

  <section class="lt-rail-card" aria-label="Related pages">
    <div class="lt-rail-head"><h2 class="lt-card-title">Related Pages</h2></div>
    <div class="lt-quick-links">
      <a href="/predictions"><span>Predictions &amp; calibration</span><span>&rarr;</span></a>
      <a href="/research"><span>Research Lab</span><span>&rarr;</span></a>
      <a href="/live-trading"><span>Live Trading</span><span>&rarr;</span></a>
      <a href="/operations"><span>Diagnostics &amp; data coverage</span><span>&rarr;</span></a>
    </div>
  </section>
</aside>
</div>"""

    script = r"""
wsLoadVersion();
function renderKv(id, pairs) {
  var el = wsEl(id); if (!el) return;
  while (el.firstChild) el.removeChild(el.firstChild);
  var dl = document.createElement('dl'); dl.className = 'ws-kv';
  pairs.forEach(function (pair) {
    var dt = document.createElement('dt'); dt.textContent = pair[0];
    var dd = document.createElement('dd'); dd.textContent = pair[1] == null || pair[1] === '' ? 'UNAVAILABLE' : String(pair[1]);
    dl.appendChild(dt); dl.appendChild(dd);
  });
  el.appendChild(dl);
}
wsFetch('/api/v1/market/snapshot').then(function (data) {
  var snap = data.snapshot || {}; var f = snap.features || {}; var market = f.market || {};
  var tick = market.symbol_tick || {};
  wsText('wsMarketOverview', '');
  renderKv('wsMarketOverview', [
    ['Snapshot status', String(data.status || 'unknown') + ' \u00b7 ' + String(data.freshness || 'unknown')],
    ['Symbol', f.symbol || 'XAUUSD'],
    ['Bid / Ask', (tick.bid != null ? tick.bid : 'UNAVAILABLE') + ' / ' + (tick.ask != null ? tick.ask : 'UNAVAILABLE')],
    ['Spread', market.spread != null ? String(market.spread) : 'UNAVAILABLE'],
    ['Session', market.session || 'UNAVAILABLE'],
    ['Execution bar', f.execution_bar || 'UNAVAILABLE'],
    ['Context bar', f.context_bar || 'UNAVAILABLE']
  ]);
  var tfs = f.timeframes || {};
  renderKv('wsStructure', [['M15', (tfs.M15 && tfs.M15.status) || 'UNAVAILABLE'], ['H4', (tfs.H4 && tfs.H4.status) || 'UNAVAILABLE'], ['H1', 'UNAVAILABLE \u00b7 not collected in v1'], ['D1', 'UNAVAILABLE \u00b7 not collected in v1']]);
  var technicals = f.technicals || {}; var indicators = technicals.indicators || {};
  renderKv('wsVolatility', [
    ['ATR', indicators.atr != null ? String(indicators.atr) : 'UNAVAILABLE'],
    ['Technical validity', technicals.is_valid === true ? 'VALID' : 'UNAVAILABLE'],
    ['Data quality', f.data_quality && Object.keys(f.data_quality).length ? wsJson(f.data_quality) : 'UNAVAILABLE']
  ]);
  var fundamentals = f.fundamentals || {};
  var pairs = [];
  if (fundamentals.score != null) pairs.push(['Fundamental score', String(fundamentals.score)]);
  if (fundamentals.stale_inputs) pairs.push(['Stale inputs', (fundamentals.stale_inputs || []).join(', ') || 'none']);
  if (fundamentals.missing_inputs) pairs.push(['Missing inputs', (fundamentals.missing_inputs || []).join(', ') || 'none']);
  if (!pairs.length) { wsText('wsMacro', 'UNAVAILABLE \u2014 no fundamental inputs recorded in the latest snapshot.'); }
  else renderKv('wsMacro', pairs);
  var pit = f.point_in_time || {};
  var sourceVersions = f.source_versions || {};
  wsText('wsProvenanceRaw', wsJson({
    snapshot_id: snap.snapshot_id || 'UNAVAILABLE',
    scope_id: snap.scope_id || null,
    scope_version: snap.scope_version || null,
    manifest_hash: snap.manifest_hash || null,
    bar_time_utc: snap.bar_time_utc || null,
    created_at_utc: snap.created_at_utc || null,
    point_in_time: f.point_in_time || null,
    source_versions: f.source_versions || null
  }));
  var provenanceRows = [
    ['Snapshot ID', snap.snapshot_id || 'UNAVAILABLE'],
    ['Snapshot status', String(data.status || 'unknown') + ' · ' + String(data.freshness || 'unknown')],
    ['Scope', snap.scope_id ? (String(snap.scope_id) + (snap.scope_version ? ' · v' + String(snap.scope_version) : '')) : 'UNAVAILABLE'],
    ['Bar time (local)', wsTime(snap.bar_time_utc)],
    ['Point-in-time as of (local)', wsTime(pit.as_of_utc)],
    ['Captured at (local)', wsTime(pit.captured_at_utc || snap.created_at_utc)],
    ['Manifest hash', snap.manifest_hash || 'UNAVAILABLE']
  ];
  Object.keys(sourceVersions).sort().forEach(function (key) {
    var rawVal = String(sourceVersions[key] == null ? '' : sourceVersions[key]);
    var cut = rawVal.indexOf(':');
    var source = cut > 0 ? rawVal.slice(0, cut) : rawVal;
    var stamp = cut > 0 ? rawVal.slice(cut + 1) : '';
    provenanceRows.push([
      wsHuman(key),
      source.replace(/_/g, ' ').toUpperCase() + (stamp ? ' · ' + wsTime(stamp) : '')
    ]);
  });
  wsFacts('wsProvenance', provenanceRows);
  wsText('wsUnavailable', 'H1 / D1 timeframes: UNAVAILABLE (not collected in v1). Real yields, USD index, ETF flows, COT, economic calendar and news feeds: NOT CONFIGURED in v1 data scope; no values are invented.');
}).catch(function (e) {
  wsText('wsMarketOverview', 'UNAVAILABLE \u2014 ' + String(e.message || e));
  wsText('wsStructure', 'UNAVAILABLE'); wsText('wsVolatility', 'UNAVAILABLE'); wsText('wsMacro', 'UNAVAILABLE');
});
wsFetch('/api/v1/intelligence/latest').then(function (data) {
  var status = String(data.status || 'unavailable').toUpperCase();
  var assessment = data.assessment || null;
  wsTone('wsIntelStatus', status === 'OK' && assessment && assessment.status === 'OK' ? 'purple' : (status === 'OK' ? 'amber' : 'neutral'));
  wsText('wsIntelStatus', status === 'OK' && assessment && assessment.status === 'OK' ? 'AI ACTIVE' : status.replace(/_/g, ' '));
  if (status === 'OK' && assessment && assessment.status === 'OK') {
    wsText('wsIntelSummary', assessment.summary || 'Assessment recorded without summary text.');
    wsText('wsIntelMeta', 'model ' + (assessment.model_id || 'n/a') + ' \u00b7 prompt ' + (assessment.prompt_id || 'n/a') + ' \u00b7 created ' + (assessment.created_at_utc || 'n/a') + ' \u00b7 expires ' + (assessment.expires_at_utc || 'n/a'));
    var factors = assessment.factors || [];
    var pairs = factors.map(function (f) { return [String(f.name || f.factor || 'factor'), String(f.stance || f.direction || f.value || '\u2014')]; });
    renderKv('wsRegime', pairs.length ? pairs : [['factors', 'UNAVAILABLE \u2014 no factors returned']]);
    wsText('wsConflicts', factors.length ? 'Review factor stances above; contradictions are never collapsed into one hidden score.' : 'UNAVAILABLE \u2014 no contradictory-evidence breakdown in this assessment.');
  } else {
    wsText('wsIntelSummary', 'AI INTELLIGENCE UNAVAILABLE \u2014 DETERMINISTIC ENGINE OPERATIONAL. ' + String(data.reason || status));
    wsText('wsIntelMeta', 'freshness ' + String(data.freshness || 'unknown') + ' \u00b7 service ' + String((data.service && data.service.status) || 'unknown'));
    wsText('wsRegime', 'UNAVAILABLE \u2014 no current valid AI assessment.');
    wsText('wsConflicts', 'UNAVAILABLE \u2014 no current valid AI assessment.');
  }
}).catch(function (e) {
  wsTone('wsIntelStatus', 'red'); wsText('wsIntelStatus', 'UNAVAILABLE');
  wsText('wsIntelSummary', 'AI INTELLIGENCE UNAVAILABLE \u2014 DETERMINISTIC ENGINE OPERATIONAL. ' + String(e.message || e));
  wsText('wsRegime', 'UNAVAILABLE'); wsText('wsConflicts', 'UNAVAILABLE');
});
"""

    body = (
        _sidebar_html("intelligence", main=False)
        + "\n"
        + topbar
        + "\n"
        + main
        + '<footer class="footer"><span>QUANTMENT · GOLD BOT · Market Analysis · read-only surface · loopback only · no MT5 import</span>'
        '<span>The deterministic engine remains the sole execution authority. Missing data is never invented.</span></footer>\n'
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#05070c">
<meta name="color-scheme" content="dark">
<meta name="description" content="Quantment Gold Bot - Market Analysis: observed market data, deterministic features and advisory AI interpretation.">
<title>Quantment - Gold Bot - Market Analysis</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" type="image/png" sizes="192x192" href="/assets/icon-192.png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<script>{THEME_BOOT}</script>
<style>{_CSS}{LT_CSS}{MARKET_ANALYSIS_CSS}{WS_PREMIUM_CSS}{THEME_CSS}</style>
</head>
<body class="lt-page">
{body}
<script>
{BASE_JS}
{script}
{_SIDEBAR_JS}
</script>
</body>
</html>"""


WS_PREMIUM_CSS = r"""
.lt-ws-shell .lt-main,.lt-ws-shell .lt-rail{gap:16px}
.lt-ma-boundary{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:12px;padding-top:12px;border-top:1px solid var(--lt-border)}
.lt-grid-2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.lt-dash-ai{display:flex;flex-direction:column;gap:4px;margin-top:6px}
.lt-dash-ai strong{font-size:20px;font-weight:700;color:var(--lt-text);letter-spacing:-.01em;overflow-wrap:anywhere}
.lt-quick-links{display:flex;flex-direction:column;gap:8px;margin-top:12px}
.lt-quick-links a{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:9px 11px;border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-surface);color:var(--lt-text);text-decoration:none;font-size:11px;font-weight:600}
.lt-quick-links a:hover{border-color:var(--lt-accent);color:var(--lt-accent2)}
.lt-ws-shell .lt-rail{gap:14px}
.ws-metric-row{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.lt-page .ws-kv{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:0 12px;margin:0;font-size:11.5px}
.lt-page .ws-kv dt{color:var(--lt-muted);padding:7px 0;border-bottom:1px solid color-mix(in srgb,var(--lt-border) 60%,transparent);overflow-wrap:anywhere;font-weight:500}
.lt-page .ws-kv dd{margin:0;color:var(--lt-text);padding:7px 0;border-bottom:1px solid color-mix(in srgb,var(--lt-border) 60%,transparent);text-align:right;overflow-wrap:anywhere;font-weight:600;font-variant-numeric:tabular-nums}
.lt-page .ws-pre{margin:10px 0 0;padding:11px 12px;border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-inset);color:var(--lt-text);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:10.5px;line-height:1.55;white-space:pre-wrap;overflow:auto;max-height:240px}
.lt-page .ws-pre.ws-text{font-family:inherit;font-size:11.5px;line-height:1.55}
.lt-page .ws-note{margin:8px 0 0;font-size:11px;line-height:1.5;color:var(--lt-muted)}
.lt-page .ws-kv + .ws-note{margin-top:10px}
.lt-page .ws-table{width:100%;border-collapse:collapse;font-size:11.5px;font-variant-numeric:tabular-nums}
.lt-page .ws-table th{text-align:left;padding:8px 10px;border-bottom:1px solid var(--lt-border);color:var(--lt-muted);font-size:9.5px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;white-space:nowrap}
.lt-page .ws-table td{padding:9px 10px;border-bottom:1px solid color-mix(in srgb,var(--lt-border) 60%,transparent);color:var(--lt-text);overflow-wrap:anywhere;vertical-align:middle}
.lt-page .ws-table tr:last-child td{border-bottom:none}
.lt-page .ws-table tbody tr:hover{background:color-mix(in srgb,var(--lt-accent) 6%,transparent)}
.lt-ws-table-wrap{margin-top:12px;border:1px solid var(--lt-border);border-radius:10px;overflow:auto;background:var(--lt-inset)}
.lt-page .ws-list{list-style:none;margin:12px 0 0;padding:0;display:flex;flex-direction:column;gap:8px}
.lt-page .ws-list li{border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-surface);padding:10px 12px;font-size:11.5px;line-height:1.55;color:var(--lt-text);overflow-wrap:anywhere}
.lt-page .ws-banner{margin:12px 0 0;padding:11px 13px;border-radius:10px;border:1px solid var(--lt-border);background:var(--lt-surface);color:var(--lt-text);font-size:12px;line-height:1.55}
.lt-page .ws-banner.ok{border-color:color-mix(in srgb,var(--lt-pos) 40%,transparent);background:color-mix(in srgb,var(--lt-pos) 8%,transparent);color:var(--lt-pos)}
.lt-page .ws-banner.warn{border-color:color-mix(in srgb,var(--lt-warn) 40%,transparent);background:color-mix(in srgb,var(--lt-warn) 8%,transparent);color:var(--lt-warn)}
.lt-page .ws-banner.error{border-color:color-mix(in srgb,var(--lt-neg) 42%,transparent);background:color-mix(in srgb,var(--lt-neg) 8%,transparent);color:var(--lt-neg)}
.lt-page .ws-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center}
.lt-page .ws-pill{display:inline-block;border:1px solid var(--lt-border);border-radius:6px;padding:2px 7px;font-size:9.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--lt-muted);background:var(--lt-surface)}
.lt-page .ws-prob{display:inline-flex;align-items:center;gap:6px;font-variant-numeric:tabular-nums}
.lt-page .ws-prob i{display:inline-block;width:44px;height:5px;border-radius:999px;background:var(--lt-inset);border:1px solid var(--lt-border);overflow:hidden;font-style:normal}
.lt-page .ws-prob i b{display:block;height:100%;background:var(--lt-accent2);border-radius:999px}
.lt-page .ws-prob.up i b{background:var(--lt-pos)}
.lt-page .ws-prob.down i b{background:var(--lt-neg)}
.lt-page .ws-prob.flat i b{background:var(--lt-muted)}
.lt-page .ws-json-key{color:var(--lt-accent2)}
.ws-facts{margin-top:10px;min-width:0}
.ws-fact-group + .ws-fact-group{margin-top:12px;padding-top:10px;border-top:1px solid var(--lt-border)}
.ws-group-title{margin-bottom:4px;font-size:9.5px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--lt-muted)}
.ws-flag{display:inline-flex;align-items:center;border:1px solid var(--lt-border);border-radius:5px;padding:1px 6px;font-size:9.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase}
.ws-flag.ok{color:var(--lt-pos);border-color:color-mix(in srgb,var(--lt-pos) 42%,transparent);background:color-mix(in srgb,var(--lt-pos) 8%,transparent)}
.ws-flag.bad{color:var(--lt-neg);border-color:color-mix(in srgb,var(--lt-neg) 42%,transparent);background:color-mix(in srgb,var(--lt-neg) 8%,transparent)}
.ws-muted{color:var(--lt-muted)}
.ws-chip-row{display:inline-flex;gap:4px;flex-wrap:wrap;justify-content:flex-end}
.ws-chip{display:inline-block;border:1px solid var(--lt-border);border-radius:5px;padding:1px 6px;font-size:10px;font-weight:600;color:var(--lt-text);background:var(--lt-surface)}
.ws-inline-json{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:10px;white-space:pre-wrap;word-break:break-word}
.ws-details{margin-top:12px;border-top:1px solid var(--lt-border);padding-top:10px}
.ws-details>summary{cursor:pointer;font-size:10.5px;font-weight:600;color:var(--lt-muted);list-style:none;display:flex;justify-content:space-between;align-items:center;gap:8px}
.ws-details>summary::-webkit-details-marker{display:none}
.ws-details>summary::after{content:"+";color:var(--lt-muted)}
.ws-details[open]>summary::after{content:"−"}
.ws-details[open]>summary{margin-bottom:8px;color:var(--lt-text)}
.ws-json{margin:0;padding:11px 12px;border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-inset);color:var(--lt-text);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:10.5px;line-height:1.55;white-space:pre-wrap;overflow:auto;max-height:280px}
@media (max-width:900px){.ws-metric-row{grid-template-columns:1fr}.lt-grid-2{grid-template-columns:1fr}}
"""


def _ws_topbar(title: str, subtitle: str, chips: str, *, version_id: str = "wsVersionChip") -> str:
    return f"""<header class="lt-topbar" role="banner">
  <div class="lt-topbar-left">
    <h1 class="lt-title">{html.escape(title)}</h1>
    <p class="lt-subtitle">{html.escape(subtitle)}</p>
  </div>
  <div class="lt-topbar-mid" aria-label="Page status">
    {chips}
    <span class="lt-updated">BUILD <b id="{version_id}">—</b></span>
  </div>
  <div class="lt-topbar-right controls">
    <a class="btn btn-primary" href="/live-trading">Live Trading</a>
    <a class="btn btn-ghost" href="/">Dashboard</a>
  </div>
</header>"""


def _ws_footer(name: str) -> str:
    return (
        f'<footer class="footer"><span>QUANTMENT · GOLD BOT · {html.escape(name)} · read-only surface · loopback only · no MT5 import</span>'
        "<span>The deterministic engine remains the sole execution authority. Missing data is never invented.</span></footer>\n"
    )


def _render_premium_ws(*, active: str, doc_title: str, description: str, title: str, subtitle: str,
                       chips: str, main_html: str, rail_html: str, script: str, extra_css: str = "") -> str:
    body = (
        _sidebar_html(active, main=False)
        + "\n"
        + _ws_topbar(title, subtitle, chips)
        + "\n"
        + '<div class="lt-shell lt-ws-shell">'
        + main_html
        + "\n"
        + rail_html
        + "</div>\n"
        + _ws_footer(title)
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#05070c">
<meta name="color-scheme" content="dark">
<meta name="description" content="{html.escape(description)}">
<title>Quantment - Gold Bot - {html.escape(doc_title)}</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" type="image/png" sizes="192x192" href="/assets/icon-192.png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<script>{THEME_BOOT}</script>
<style>{_CSS}{LT_CSS}{WS_PREMIUM_CSS}{extra_css}{THEME_CSS}</style>
</head>
<body class="lt-page">
{body}
<script>
{BASE_JS}
{script}
{_SIDEBAR_JS}
</script>
</body>
</html>"""


def _render_predictions() -> str:
    chips = (
        '<span class="lt-chip">FORECASTS · CALIBRATION · OUTCOMES</span>'
        '<span class="intel-chip tone-neutral" id="wsPredStatus">PENDING</span>'
        '<span class="intel-chip tone-neutral" id="wsCalibrationChip">PENDING</span>'
        '<span class="intel-chip tone-red">AI CANNOT EXECUTE</span>'
    )
    main = """<main class="lt-main" id="mainWorkspace">
  <a class="skip-link" href="#mainWorkspace">Skip to main content</a>
  <section class="lt-card" aria-label="Forecast summary">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Prediction — separate from execution</p>
        <h2 class="lt-card-title">Forecast Workspace</h2>
        <p class="lt-card-sub" id="wsPredSummary">PENDING — loading baseline predictions. A correct forecast does not mean an entry was justified.</p>
      </div>
    </div>
    <div class="lt-ma-boundary">
      <span class="intel-chip tone-gold">ADVISORY ONLY</span>
      <span class="intel-chip tone-red">AI CANNOT EXECUTE</span>
      <span class="lt-meta" style="margin:0">Baseline probabilities are model output, never an execution instruction and never a guarantee.</span>
    </div>
  </section>

  <section class="ws-metric-row" aria-label="Calibration metrics">
    <div class="lt-metric">
      <span class="lt-metric-label">Calibration state</span>
      <strong class="lt-metric-value" id="wsCalState">&mdash;</strong>
      <span class="lt-metric-sub">INSUFFICIENT_DATA stays explicit until enough samples resolve.</span>
    </div>
    <div class="lt-metric">
      <span class="lt-metric-label">Resolved samples</span>
      <strong class="lt-metric-value" id="wsCalSamples">&mdash;</strong>
      <span class="lt-metric-sub">Resolved / minimum required samples.</span>
    </div>
    <div class="lt-metric">
      <span class="lt-metric-label">Hit rate</span>
      <strong class="lt-metric-value" id="wsCalHitRate">&mdash;</strong>
      <span class="lt-metric-sub">Shown only when the prediction store reports it.</span>
    </div>
  </section>

  <section class="lt-card" aria-label="Current horizon predictions">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Current horizons</p>
        <h2 class="lt-card-title">Horizon Predictions</h2>
        <p class="lt-card-sub">Directional probabilities for each horizon, shown exactly as recorded.</p>
      </div>
    </div>
    <div class="lt-ws-table-wrap">
      <table class="ws-table">
        <thead><tr><th>Horizon</th><th>State</th><th>Up</th><th>Flat</th><th>Down</th><th>Direction</th><th>Expires</th></tr></thead>
        <tbody id="wsPredRows"><tr><td colspan="7">PENDING</td></tr></tbody>
      </table>
    </div>
    <p class="ws-note">Probabilities are baseline model output and are never presented as calibrated below the minimum sample size.</p>
  </section>

  <section class="lt-card" aria-label="Prediction history">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Immutable records</p>
        <h2 class="lt-card-title">Prediction History</h2>
        <p class="lt-card-sub">Historical predictions are immutable in the prediction store. Unresolved or expired rows are shown as recorded, never rewritten.</p>
      </div>
    </div>
    <div class="lt-ws-table-wrap">
      <table class="ws-table">
        <thead><tr><th>Created</th><th>Horizon</th><th>Direction</th><th>Outcome</th><th>Model</th></tr></thead>
        <tbody id="wsPredHistory"><tr><td colspan="5">PENDING</td></tr></tbody>
      </table>
    </div>
  </section>
</main>"""
    rail = """<aside class="lt-rail" aria-label="Prediction context">
  <section class="lt-rail-card" aria-label="Calibration detail">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Calibration</h2>
      <span class="intel-chip tone-amber">HONEST</span>
    </div>
    <pre class="ws-pre ws-text" id="wsCalibrationDetail">PENDING</pre>
  </section>
  <section class="lt-rail-card" aria-label="Model metadata">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Model Metadata</h2>
      <span class="intel-chip tone-neutral">READ ONLY</span>
    </div>
    <pre class="ws-pre ws-text" id="wsPredictionMeta">PENDING</pre>
  </section>
  <section class="lt-rail-card" aria-label="Related pages">
    <div class="lt-rail-head"><h2 class="lt-card-title">Related Pages</h2></div>
    <div class="lt-quick-links">
      <a href="/intelligence"><span>Market Analysis</span><span>&rarr;</span></a>
      <a href="/research"><span>Research Lab</span><span>&rarr;</span></a>
      <a href="/policies"><span>Strategies</span><span>&rarr;</span></a>
      <a href="/live-trading"><span>Live Trading</span><span>&rarr;</span></a>
    </div>
  </section>
</aside>"""
    script = r"""
wsLoadVersion();
function probCell(value, side) {
  var v = value == null || isNaN(Number(value)) ? null : Number(value);
  var pct = v == null ? 0 : Math.max(0, Math.min(1, v)) * 100;
  var text = v == null ? 'UNAVAILABLE' : (pct).toFixed(1) + '%';
  return '<span class="ws-prob ' + side + '"><i><b style="width:' + pct.toFixed(1) + '%"></b></i>' + text + '</span>';
}
function esc(v) { return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]; }); }
function setBody(id, rowsHtml) {
  var el = wsEl(id);
  if (el) { el.innerHTML = rowsHtml; }
}
wsFetch('/api/v1/predictions/latest').then(function (data) {
  var status = String(data.status || 'unavailable').toUpperCase();
  wsTone('wsPredStatus', status === 'OK' ? 'green' : 'neutral');
  wsText('wsPredStatus', status === 'OK' ? ('FRESH · ' + String(data.freshness || '')) : status);
  var preds = data.predictions || [];
  var rows = preds.map(function (p) {
    var state = p.is_current === false ? 'EXPIRED' : String(p.status || 'OK');
    return '<tr>'
      + '<td>' + esc(wsHorizon(p.horizon_bars)) + '</td>'
      + '<td>' + esc(state) + '</td>'
      + '<td>' + probCell(p.p_up, 'up') + '</td>'
      + '<td>' + probCell(p.p_flat, 'flat') + '</td>'
      + '<td>' + probCell(p.p_down, 'down') + '</td>'
      + '<td>' + esc(p.planned_direction || '—') + '</td>'
      + '<td>' + esc(p.expires_at_utc || '—') + '</td>'
      + '</tr>';
  }).join('');
  if (!rows) { rows = '<tr><td colspan="7">' + (status === 'OK' ? 'No current predictions recorded.' : esc(String(data.reason || 'No prediction data available.'))) + '</td></tr>'; }
  setBody('wsPredRows', rows);
  wsText('wsPredSummary', status === 'OK' ? ('Baseline predictions loaded (' + preds.length + ' rows). Calibration is reported separately below; this is not an execution instruction.') : (String(data.reason || 'No prediction data available.')));
  wsText('wsPredictionMeta', 'model: ' + ((preds[0] && preds[0].model_id) || 'UNAVAILABLE') + '\nreason: ' + String(data.reason || 'none'));
}).catch(function (e) { wsTone('wsPredStatus', 'red'); wsText('wsPredStatus', 'UNAVAILABLE'); wsText('wsPredSummary', String(e.message || e)); });
wsFetch('/api/v1/predictions/calibration').then(function (data) {
  var state = String(data.calibration_state || 'INSUFFICIENT_DATA').toUpperCase();
  wsTone('wsCalibrationChip', state === 'INSUFFICIENT_DATA' ? 'amber' : (state === 'RAW_UNCALIBRATED' ? 'amber' : 'green'));
  wsText('wsCalibrationChip', state);
  wsText('wsCalState', state);
  wsText('wsCalSamples', (data.sample_size == null ? 0 : data.sample_size) + ' / ' + (data.min_samples == null ? 'n/a' : data.min_samples));
  wsText('wsCalHitRate', data.hit_rate == null ? 'UNAVAILABLE' : wsPct(data.hit_rate));
  wsText('wsCalibrationDetail', 'state: ' + state + '\nresolved samples: ' + (data.sample_size == null ? 0 : data.sample_size) + ' / minimum ' + (data.min_samples == null ? 'n/a' : data.min_samples) + '\nhit rate: ' + (data.hit_rate == null ? 'UNAVAILABLE' : wsPct(data.hit_rate)) + '\n' + String(data.reason || 'Probabilities are never presented as calibrated below the minimum sample size.'));
}).catch(function (e) { wsText('wsCalibrationDetail', 'UNAVAILABLE — ' + String(e.message || e)); });
wsFetch('/api/v1/predictions/history?limit=20').then(function (data) {
  var rows = (data.predictions || data.history || []).map(function (p) {
    return '<tr><td>' + esc(wsTime(p.created_at_utc)) + '</td><td>' + esc(wsHorizon(p.horizon_bars)) + '</td><td>' + esc(p.planned_direction || '—') + '</td><td>' + esc(p.outcome || p.status || 'PENDING') + '</td><td>' + esc(p.model_id || '—') + '</td></tr>';
  }).join('');
  setBody('wsPredHistory', rows || '<tr><td colspan="5">No prediction history recorded yet.</td></tr>');
}).catch(function (e) { setBody('wsPredHistory', '<tr><td colspan="5">UNAVAILABLE — ' + esc(String(e.message || e)) + '</td></tr>'); });
"""
    return _render_premium_ws(
        active="predictions",
        doc_title="Predictions",
        description="Quantment Gold Bot predictions: directional horizons, calibration honesty and immutable history.",
        title="Predictions",
        subtitle="Forecast Workspace · directional horizons, calibration honesty, immutable outcomes",
        chips=chips,
        main_html=main,
        rail_html=rail,
        script=script,
    )


def _render_research() -> str:
    chips = (
        '<span class="lt-chip">HYPOTHESES · EXPERIMENTS · REPRODUCIBILITY</span>'
        '<span class="intel-chip tone-neutral" id="wsResearchStatus">PENDING</span>'
        '<span class="intel-chip tone-red">AI CANNOT EXECUTE</span>'
    )
    main = """<main class="lt-main" id="mainWorkspace">
  <a class="skip-link" href="#mainWorkspace">Skip to main content</a>
  <section class="lt-card" aria-label="Research overview">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Research Laboratory</p>
        <h2 class="lt-card-title">Reproducible Research Runs</h2>
        <p class="lt-card-sub">Research is isolated from execution. Runs are immutable, as-of filtered and reproducible; small samples stay labelled INSUFFICIENT_DATA.</p>
      </div>
    </div>
    <p class="ws-note">Scheduled autonomous agents and hypothesis queues are not yet implemented and are shown honestly.</p>
  </section>

  <section class="lt-card" aria-label="Recorded runs">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Recorded runs</p>
        <h2 class="lt-card-title">Runs</h2>
        <p class="lt-card-sub">Latest immutable research runs from the local research store.</p>
      </div>
    </div>
    <ul class="ws-list" id="wsResearchRuns"><li>PENDING</li></ul>
  </section>

  <div class="lt-grid-2">
    <section class="lt-card" aria-label="Research agents">
      <div class="lt-card-head">
        <div>
          <p class="lt-eyebrow">Coverage</p>
          <h2 class="lt-card-title">Research Agents</h2>
        </div>
        <span class="ws-pill">NOT YET EVALUATED</span>
      </div>
      <p class="lt-card-sub">Strategy / indicator / macro / regime / prediction / performance / architecture agents are not evaluated in this release.</p>
      <p class="ws-note">Current engine supports deterministic offline analyses: feature_summary, regime_analysis, feature_importance and walk_forward.</p>
    </section>
    <section class="lt-card" aria-label="Scheduled review">
      <div class="lt-card-head">
        <div>
          <p class="lt-eyebrow">Autonomy</p>
          <h2 class="lt-card-title">Scheduled Review</h2>
        </div>
        <span class="ws-pill">UNAVAILABLE</span>
      </div>
      <p class="lt-card-sub">Periodic six-hour autonomous scheduling is unavailable in this release — run via CLI/worker.</p>
      <pre class="ws-pre">python -m goldbot.research run --analysis feature_summary</pre>
    </section>
  </div>
</main>"""
    rail = """<aside class="lt-rail" aria-label="Research context">
  <section class="lt-rail-card" aria-label="Reproducibility rules">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Reproducibility</h2>
      <span class="intel-chip tone-neutral">READ ONLY</span>
    </div>
    <p class="lt-card-sub">Research runs never touch execution. Each run is immutable, filtered as-of the run timestamp and reproducible from persisted inputs and versions.</p>
  </section>
  <section class="lt-rail-card" aria-label="Honest gaps">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Honest Gaps</h2>
      <span class="intel-chip tone-amber">UNAVAILABLE</span>
    </div>
    <p class="lt-card-sub">Autonomous scheduling, hypothesis queues and agent evaluation are not implemented yet. Small samples remain INSUFFICIENT_DATA rather than being presented as evidence.</p>
  </section>
  <section class="lt-rail-card" aria-label="Related pages">
    <div class="lt-rail-head"><h2 class="lt-card-title">Related Pages</h2></div>
    <div class="lt-quick-links">
      <a href="/predictions"><span>Predictions &amp; calibration</span><span>&rarr;</span></a>
      <a href="/policies"><span>Strategies</span><span>&rarr;</span></a>
      <a href="/intelligence"><span>Market Analysis</span><span>&rarr;</span></a>
      <a href="/operations"><span>Diagnostics</span><span>&rarr;</span></a>
    </div>
  </section>
</aside>"""
    script = r"""
wsLoadVersion();
wsFetch('/api/v1/research/runs?limit=25').then(function (data) {
  var runs = data.runs || [];
  wsTone('wsResearchStatus', 'green');
  wsText('wsResearchStatus', String(data.status || 'OK').toUpperCase() + ' · ' + runs.length + ' runs');
  var list = wsEl('wsResearchRuns'); while (list.firstChild) list.removeChild(list.firstChild);
  if (!runs.length) { var li = document.createElement('li'); li.textContent = String(data.reason || 'No research runs recorded yet.'); list.appendChild(li); return; }
  runs.forEach(function (run) {
    var li = document.createElement('li');
    li.textContent = String(run.analysis || 'run') + ' · ' + String(run.status || 'unknown') + ' · ' + String(run.run_id || '') + (run.summary ? ' — ' + String(run.summary) : '') + (run.created_at_utc ? ' · ' + String(run.created_at_utc) : '');
    list.appendChild(li);
  });
}).catch(function (e) {
  wsTone('wsResearchStatus', 'red'); wsText('wsResearchStatus', 'UNAVAILABLE');
  var list = wsEl('wsResearchRuns'); while (list.firstChild) list.removeChild(list.firstChild);
  var li = document.createElement('li'); li.textContent = 'UNAVAILABLE — ' + String(e.message || e); list.appendChild(li);
});
"""
    return _render_premium_ws(
        active="research",
        doc_title="Research Laboratory",
        description="Quantment Gold Bot Research Laboratory: reproducible runs, analyses and honest gaps.",
        title="Research Laboratory",
        subtitle="Research Lab · reproducible runs, analyses and honest gaps",
        chips=chips,
        main_html=main,
        rail_html=rail,
        script=script,
    )


def _render_policies() -> str:
    chips = (
        '<span class="lt-chip">EXPERIMENTS · SHADOW EVALUATION · HUMAN PROMOTION</span>'
        '<span class="intel-chip tone-neutral" id="wsPolicyStatus">PENDING</span>'
        '<span class="intel-chip tone-gold">ADVISORY ONLY</span>'
        '<span class="intel-chip tone-red">AI CANNOT EXECUTE</span>'
    )
    main = """<main class="lt-main" id="mainWorkspace">
  <a class="skip-link" href="#mainWorkspace">Skip to main content</a>
  <section class="lt-card" aria-label="Policy overview">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Adaptive Policies — advisory only</p>
        <h2 class="lt-card-title">Active &amp; Shadow Policy Registry</h2>
        <p class="lt-card-sub">Policies may tune only explicitly permitted analytical parameters. Promotion requires shadow evidence and explicit human approval; AI actors are refused. Protected risk and execution parameters are immutable here.</p>
      </div>
    </div>
  </section>

  <div class="lt-grid-2">
    <section class="lt-card" aria-label="Active policy">
      <div class="lt-card-head">
        <div>
          <p class="lt-eyebrow">In force</p>
          <h2 class="lt-card-title">Active Policy</h2>
        </div>
      </div>
      <div class="lt-dash-ai">
        <strong id="wsActivePolicy">PENDING</strong>
      </div>
      <div class="ws-facts" id="wsPolicyMeta"><p class="lt-meta">PENDING</p></div>
      <div class="ws-facts" id="wsPolicyParams"><p class="lt-meta">PENDING</p></div>
      <details class="ws-details">
        <summary>Raw policy JSON</summary>
        <pre class="ws-json" id="wsPolicyParamsRaw">PENDING</pre>
      </details>
    </section>
    <section class="lt-card" aria-label="Protected parameters">
      <div class="lt-card-head">
        <div>
          <p class="lt-eyebrow">Immutable</p>
          <h2 class="lt-card-title">Protected Parameters</h2>
        </div>
        <span class="ws-pill">IMMUTABLE</span>
      </div>
      <p class="lt-card-sub">The following are never tunable by a policy: risk per trade, minimum-lot guard, leverage cap, daily-loss halt, max drawdown flatten/halt, kill switch, stop protection, execution mode, broker permissions, auto-execute authorizations, SL/TP and exit arbitration.</p>
      <p class="ws-note">Adaptive changes stay inside analytical parameters only; the deterministic engine remains the sole execution authority.</p>
    </section>
  </div>

  <section class="lt-card" aria-label="Registered policies">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Registry</p>
        <h2 class="lt-card-title">Registered Policies</h2>
      </div>
    </div>
    <div class="lt-ws-table-wrap">
      <table class="ws-table">
        <thead><tr><th>Policy</th><th>Status</th><th>Version</th></tr></thead>
        <tbody id="wsPolicyList"><tr><td colspan="3">PENDING</td></tr></tbody>
      </table>
    </div>
  </section>

  <section class="lt-card" aria-label="Audit events">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">History</p>
        <h2 class="lt-card-title">Audit Events</h2>
        <p class="lt-card-sub">Every policy change is recorded with actor, timestamp and reason.</p>
      </div>
    </div>
    <ul class="ws-list" id="wsPolicyEvents"><li>PENDING</li></ul>
  </section>
</main>"""
    rail = """<aside class="lt-rail" aria-label="Policy context">
  <section class="lt-rail-card" aria-label="Promotion rules">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Promotion Rules</h2>
      <span class="intel-chip tone-neutral">HUMAN GATED</span>
    </div>
    <p class="lt-card-sub">Shadow candidates must accumulate evidence before any promotion. Promotion requires explicit human approval; AI actors are refused and automatic promotion/rollback UI remains TODO.</p>
  </section>
  <section class="lt-rail-card" aria-label="Advisory boundary">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Authority Boundary</h2>
      <span class="intel-chip tone-red">AI CANNOT EXECUTE</span>
    </div>
    <p class="lt-card-sub">Policies are advisory parameters only. Entries, exits, sizing, SL/TP and risk limits are owned by the deterministic engine and cannot be overridden from here.</p>
  </section>
  <section class="lt-rail-card" aria-label="Related pages">
    <div class="lt-rail-head"><h2 class="lt-card-title">Related Pages</h2></div>
    <div class="lt-quick-links">
      <a href="/live-trading"><span>Live Trading</span><span>&rarr;</span></a>
      <a href="/research"><span>Research Lab</span><span>&rarr;</span></a>
      <a href="/performance"><span>Trade History</span><span>&rarr;</span></a>
      <a href="/settings"><span>AI &amp; gateway settings</span><span>&rarr;</span></a>
    </div>
  </section>
</aside>"""
    script = r"""
wsLoadVersion();
wsFetch('/api/v1/policies').then(function (data) {
  var status = String(data.status || 'unavailable').toUpperCase();
  wsTone('wsPolicyStatus', status === 'OK' ? 'green' : 'neutral'); wsText('wsPolicyStatus', status);
  var active = data.active || null;
  if (status === 'OK' && active) {
    wsText('wsActivePolicy', active.policy_id || 'UNAVAILABLE');
    wsText('wsPolicyParamsRaw', wsJson(active));
    wsFacts('wsPolicyMeta', [
      ['Status', active.status || 'UNAVAILABLE'],
      ['Advisory only', active.advisory_only === true ? true : (active.advisory_only === false ? false : null)],
      ['Created by', active.created_by || 'UNAVAILABLE'],
      ['Updated (local)', wsTime(active.updated_at_utc || active.created_at_utc)],
      ['Description', active.description || active.note || 'UNAVAILABLE']
    ]);
    var params = active.parameters || {};
    var paramRows = [];
    Object.keys(params).forEach(function (key) {
      var value = params[key];
      if (key === 'prediction_horizons' && Array.isArray(value)) {
        paramRows.push(['Prediction horizons', value.map(function (h) { return wsHorizon(h); })]);
      } else if ((key === 'min_directional_confidence' || key === 'intelligence_weight') && value != null && !isNaN(Number(value))) {
        paramRows.push([wsHuman(key), Number(value).toFixed(2)]);
      } else {
        paramRows.push([wsHuman(key), value]);
      }
    });
    wsFacts('wsPolicyParams', paramRows.length ? paramRows : [['Parameters', 'UNAVAILABLE']]);
  } else {
    wsText('wsActivePolicy', 'NOT CONFIGURED');
    wsText('wsPolicyParamsRaw', wsJson({ status: status, reason: data.reason || null }));
    wsFacts('wsPolicyMeta', [['Status', status]]);
    wsText('wsPolicyParams', String(data.reason || 'No active policy found.'));
  }
  wsSetRows('wsPolicyList', (data.policies || []).map(function (p) { return [p.policy_id || '—', p.status || '—', p.version == null ? '—' : String(p.version)]; }));
  var ev = wsEl('wsPolicyEvents'); while (ev.firstChild) ev.removeChild(ev.firstChild);
  var events = data.events || [];
  if (!events.length) { var li = document.createElement('li'); li.textContent = 'No policy events recorded.'; ev.appendChild(li); }
  events.forEach(function (e) { var li = document.createElement('li'); li.textContent = String(e.event_type || 'event') + ' · ' + String(e.actor || '') + ' · ' + String(e.created_at_utc || e.at_utc || '') + (e.reason ? ' — ' + String(e.reason) : ''); ev.appendChild(li); });
}).catch(function (e) { wsTone('wsPolicyStatus', 'red'); wsText('wsPolicyStatus', 'UNAVAILABLE'); wsText('wsActivePolicy', 'UNAVAILABLE'); wsText('wsPolicyParams', String(e.message || e)); });
"""
    return _render_premium_ws(
        active="policies",
        doc_title="Strategies",
        description="Quantment Gold Bot Strategies: Adaptive Policies registry, shadow candidates and audit events.",
        title="Strategies",
        subtitle="Adaptive Policies · registry, shadow candidates, human-gated promotion",
        chips=chips,
        main_html=main,
        rail_html=rail,
        script=script,
    )


def _render_ai() -> str:
    chips = (
        '<span class="lt-chip">PROVIDER STATUS · AUTHORITY BOUNDARY · DIAGNOSTICS</span>'
        '<span class="intel-chip tone-neutral" id="wsAiState">PENDING</span>'
        '<span class="intel-chip tone-red">AI CANNOT EXECUTE</span>'
    )
    main = """<main class="lt-main" id="mainWorkspace">
  <a class="skip-link" href="#mainWorkspace">Skip to main content</a>
  <section class="lt-card" aria-label="AI availability">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">AI &amp; Models — operations</p>
        <h2 class="lt-card-title">AI Availability &amp; Gateway</h2>
        <p class="lt-card-sub">AI availability and provider diagnostics, clearly separated from trading-engine availability.</p>
      </div>
    </div>
    <p class="ws-banner" id="wsAiBanner">PENDING — loading AI configuration and gateway state.</p>
  </section>

  <div class="lt-grid-2">
    <section class="lt-card" aria-label="Configured provider">
      <div class="lt-card-head">
        <div>
          <p class="lt-eyebrow">Provider</p>
          <h2 class="lt-card-title">Configured Provider</h2>
        </div>
      </div>
      <pre class="ws-pre ws-text" id="wsAiProvider">PENDING</pre>
    </section>
    <section class="lt-card" aria-label="Last connection test">
      <div class="lt-card-head">
        <div>
          <p class="lt-eyebrow">Connectivity</p>
          <h2 class="lt-card-title">Last Connection Test</h2>
        </div>
      </div>
      <pre class="ws-pre ws-text" id="wsAiLastTest">PENDING</pre>
    </section>
  </div>

  <section class="lt-card" aria-label="Sanitized gateway state">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Sanitized</p>
        <h2 class="lt-card-title">Gateway State</h2>
        <p class="lt-card-sub">Secrets are never included. API keys stay server-side and masked.</p>
      </div>
    </div>
    <div class="ws-facts" id="wsGateway"><p class="lt-meta">PENDING</p></div>
    <p class="ws-note" id="wsGatewayNote"></p>
    <p class="ws-note" id="wsAuthorityStatement"></p>
    <details class="ws-details">
      <summary>Raw JSON</summary>
      <pre class="ws-json" id="wsGatewayRaw">PENDING</pre>
    </details>
  </section>

  <section class="lt-card" aria-label="Actions">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Diagnostics</p>
        <h2 class="lt-card-title">Actions</h2>
      </div>
    </div>
    <div class="ws-actions">
      <button id="wsTestAiBtn" class="btn btn-primary" type="button">Test AI Connection</button>
      <button id="wsRefreshAiBtn" class="btn btn-secondary" type="button">Refresh AI Panels</button>
      <a class="btn btn-ghost" href="/settings">Open AI Settings</a>
    </div>
    <p class="ws-note">Harmless structured-output test request only. Refresh captures a snapshot and runs optional predictions/intelligence once when data is fresh; never touches the execution pathway.</p>
    <pre class="ws-pre ws-text" id="wsTestResult">No test run from this page yet.</pre>
  </section>

  <section class="lt-card" aria-label="Not yet evaluated">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Roadmap</p>
        <h2 class="lt-card-title">Model / Routing / Local Inference</h2>
      </div>
      <span class="ws-pill">NOT YET EVALUATED</span>
    </div>
    <p class="lt-card-sub">Task-to-model routing, multi-provider fallback, local model discovery and usage/cost controls are not evaluated in this release. Current release supports one OpenAI-compatible provider profile configured in Settings.</p>
  </section>
</main>"""
    rail = """<aside class="lt-rail" aria-label="AI context">
  <section class="lt-rail-card" aria-label="Authority boundary">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Authority Boundary</h2>
      <span class="intel-chip tone-red">AI CANNOT EXECUTE</span>
    </div>
    <p class="lt-card-sub">AI output is advisory commentary only. The deterministic engine owns entries, exits, sizing, stops, targets and risk limits.</p>
  </section>
  <section class="lt-rail-card" aria-label="Related pages">
    <div class="lt-rail-head"><h2 class="lt-card-title">Related Pages</h2></div>
    <div class="lt-quick-links">
      <a href="/settings"><span>AI integration settings</span><span>&rarr;</span></a>
      <a href="/intelligence"><span>Market Analysis</span><span>&rarr;</span></a>
      <a href="/predictions"><span>Predictions</span><span>&rarr;</span></a>
      <a href="/operations"><span>Diagnostics</span><span>&rarr;</span></a>
    </div>
  </section>
</aside>"""
    script = r"""
wsLoadVersion();
function aiState(settings) {
  if (settings.kill_switch_engaged) return ['AI DISABLED', 'error'];
  if (settings.source === 'environment' || settings.configured) {
    var lt = settings.last_test;
    if (lt && lt.status && lt.status !== 'CONNECTION_SUCCESSFUL') return ['AI PROVIDER UNAVAILABLE', 'error'];
    if (settings.configured) return ['AI ACTIVE', 'purple'];
  }
  return ['AI CONFIGURATION REQUIRED', 'warn'];
}
function loadSettings() {
  wsFetch('/api/v1/ai/settings').then(function (data) {
    var st = aiState(data);
    wsTone('wsAiState', st[1]); wsText('wsAiState', st[0]);
    var banner = wsEl('wsAiBanner');
    banner.textContent = (st[0] === 'AI ACTIVE' ? 'AI ACTIVE — advisory intelligence provider configured. The deterministic engine still owns all execution.' : 'AI INTELLIGENCE UNAVAILABLE — DETERMINISTIC ENGINE OPERATIONAL.');
    banner.className = 'ws-banner ' + (st[0] === 'AI ACTIVE' ? 'ok' : (st[0] === 'AI DISABLED' ? 'warn' : 'error'));
    wsText('wsAiProvider', 'provider: ' + String(data.provider) + '\nbase_url: ' + String(data.base_url || 'NOT CONFIGURED') + '\nmodel: ' + String(data.model || 'NOT CONFIGURED') + '\napi_key: ' + (data.api_key_configured ? 'configured (masked server-side)' : 'NOT CONFIGURED') + '\nsource: ' + String(data.source));
    var lt = data.last_test;
    wsText('wsAiLastTest', lt ? ('status: ' + String(lt.status) + '\ntested: ' + String(lt.tested_at_utc) + '\nhttp: ' + String(lt.http_status == null ? 'n/a' : lt.http_status) + '\nmessage: ' + String(lt.message || '') + '\nlast success: ' + String(lt.last_successful_connection || 'none')) : 'No connection test recorded yet.');
  }).catch(function (e) { wsTone('wsAiState', 'red'); wsText('wsAiState', 'UNAVAILABLE'); wsText('wsAiBanner', String(e.message || e)); });
}
loadSettings();
wsFetch('/api/v1/governance').then(function (g) {
  var gw = g.model_gateway || {};
  var auth = g.execution_authority || {};
  wsText('wsGatewayRaw', wsJson({
    provider: gw.provider, model: gw.model, configured: gw.configured,
    api_key_present: gw.api_key_present, base_url_configured: gw.base_url_configured,
    kill_switch_engaged: gw.kill_switch_engaged, timeout_seconds: gw.timeout_seconds,
    max_retries: gw.max_retries, daily_request_budget: gw.daily_request_budget,
    note: gw.note, authority: auth
  }));
  wsFactsGroups('wsGateway', [
    { title: 'Gateway', rows: [
      ['Provider', gw.provider || 'NOT CONFIGURED'],
      ['Model', gw.model || 'NOT CONFIGURED'],
      ['Configured', gw.configured === true ? true : (gw.configured === false ? false : null)],
      ['Base URL configured', gw.base_url_configured === true ? true : (gw.base_url_configured === false ? false : null)],
      ['API key present (masked)', gw.api_key_present === true ? true : (gw.api_key_present === false ? false : null)],
      ['Kill switch', gw.kill_switch_engaged === true, 'kill'],
      ['Timeout', gw.timeout_seconds != null ? String(gw.timeout_seconds) + ' s' : null],
      ['Max retries', gw.max_retries],
      ['Daily request budget', gw.daily_request_budget != null ? String(gw.daily_request_budget) + ' requests' : null]
    ]},
    { title: 'Execution authority', rows: [
      ['Owner', auth.owner || 'UNAVAILABLE'],
      ['AI can execute', auth.ai_can_execute === true, 'bool-inv'],
      ['AI can modify scope', auth.ai_can_modify_scope === true, 'bool-inv'],
      ['AI can modify risk', auth.ai_can_modify_risk === true, 'bool-inv'],
      ['Human confirmation step', auth.human_confirmation_step === true, 'bool'],
      ['Frozen execution files', auth.execution_surface_frozen_files]
    ]}
  ]);
  var noteEl = wsEl('wsGatewayNote');
  if (noteEl) { noteEl.textContent = gw.note ? String(gw.note) : ''; }
  var stEl = wsEl('wsAuthorityStatement');
  if (stEl) { stEl.textContent = auth.statement ? String(auth.statement) : ''; }
}).catch(function (e) { wsText('wsGateway', 'UNAVAILABLE — ' + String(e.message || e)); });
var btn = wsEl('wsTestAiBtn');
if (btn) {
  btn.addEventListener('click', function () {
    btn.disabled = true; wsText('wsTestResult', 'Testing provider connectivity…');
    wsFetch('/api/v1/ai/test-connection', { method: 'POST', headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, body: '{}' })
      .then(function (data) { wsText('wsTestResult', String(data.status) + ' — ' + String(data.message || '') + (data.http_status ? ' · HTTP ' + data.http_status : '') + (data.latency_ms != null ? ' · ' + data.latency_ms + ' ms' : '')); loadSettings(); })
      .catch(function (e) { wsText('wsTestResult', 'TEST FAILED — ' + String(e.message || e)); })
      .then(function () { btn.disabled = false; });
  });
}
var refreshBtn = wsEl('wsRefreshAiBtn');
if (refreshBtn) {
  refreshBtn.addEventListener('click', function () {
    refreshBtn.disabled = true; wsText('wsTestResult', 'Refreshing optional AI pipeline…');
    wsFetch('/api/v1/ai/refresh', { method: 'POST', headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, body: '{}' })
      .then(function (data) {
        var s = data.steps || {};
        wsText('wsTestResult', 'Snapshot: ' + String((s.snapshot || {}).freshness || (s.snapshot || {}).status || 'UNKNOWN') +
          ' · Predictions: ' + String((s.predictions || {}).status || 'UNKNOWN') +
          ' · Intelligence: ' + String((s.intelligence || {}).status || 'UNKNOWN') +
          ' · Policy: ' + String((s.policy || {}).active_policy || (s.policy || {}).status || 'UNKNOWN'));
        loadSettings();
      })
      .catch(function (e) { wsText('wsTestResult', 'REFRESH FAILED — ' + String(e.message || e)); })
      .then(function () { refreshBtn.disabled = false; });
  });
}
"""
    return _render_premium_ws(
        active="ai",
        doc_title="AI & Models",
        description="Quantment Gold Bot AI & Models: provider diagnostics, gateway state and authority boundary.",
        title="AI & Models",
        subtitle="Provider status · authority boundary · diagnostics",
        chips=chips,
        main_html=main,
        rail_html=rail,
        script=script,
    )


def _render_performance() -> str:
    body = build_trade_history_body(
        sidebar_html=_sidebar_html("performance", main=False),
        footer_html=(
            '<footer class="footer"><span>QUANTMENT · GOLD BOT · Trade History · loopback only · no MT5 import</span>'
            '<span>The deterministic engine remains the sole execution authority. Missing analytics are never invented.</span></footer>'
        ),
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#05070c">
<meta name="color-scheme" content="dark">
<meta name="description" content="Quantment Gold Bot - Trade History and Performance & Analytics from read-only ledger state.">
<title>Quantment - Gold Bot - Trade History</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" type="image/png" sizes="192x192" href="/assets/icon-192.png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<script>{THEME_BOOT}</script>
<style>{_CSS}{LT_CSS}{TRADE_HISTORY_CSS}{THEME_CSS}</style>
</head>
<body class="lt-page">
{body}
<script>
{BASE_JS}
{TRADE_HISTORY_JS}
{_SIDEBAR_JS}
</script>
</body>
</html>"""


_RENDERERS = {
    "intelligence": _render_intelligence,
    "predictions": _render_predictions,
    "research": _render_research,
    "policies": _render_policies,
    "ai": _render_ai,
    "performance": _render_performance,
}


def render_workspace_page(kind: str) -> str:
    try:
        renderer = _RENDERERS[kind]
    except KeyError as exc:  # pragma: no cover - route table validates kind
        raise ValueError(f"unknown workspace page: {kind!r}") from exc
    return renderer()
