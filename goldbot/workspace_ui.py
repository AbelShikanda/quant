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
        return body.data;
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
<style>{_CSS}{WORKSPACE_CSS}</style>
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
    <a class="btn btn-ghost" href="/settings">Settings</a>
    <a class="btn btn-ghost" href="/feedback">Feedback</a>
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


def _render_intelligence() -> str:
    body = """
<section class="panel ws-panel" aria-label="AI commentary">
  <div class="ws-head"><div><p class="ws-kicker">MODEL INTERPRETATION · AI</p><h3 class="ws-title" style="font-size:18px">AI Market Intelligence</h3></div><span class="intel-chip tone-neutral" id="wsIntelStatus">PENDING</span></div>
  <p class="ws-sub" id="wsIntelSummary">PENDING — loading the latest advisory assessment.</p>
  <p class="ws-note" id="wsIntelMeta">No assessment presented as live until loaded; expired or failed requests stay honest.</p>
</section>
<section class="ws-grid">
  <article class="ws-card"><h3>Market Overview · OBSERVED</h3><div id="wsMarketOverview">PENDING</div></article>
  <article class="ws-card"><h3>Macro Environment · DETERMINISTIC</h3><div id="wsMacro">PENDING</div></article>
  <article class="ws-card"><h3>Multi-Timeframe Structure</h3><div id="wsStructure">PENDING</div></article>
  <article class="ws-card"><h3>Volatility &amp; Data Quality</h3><div id="wsVolatility">PENDING</div></article>
  <article class="ws-card"><h3>Market Regime / AI Factors</h3><div id="wsRegime">PENDING</div></article>
  <article class="ws-card"><h3>Conflicting Evidence</h3><div id="wsConflicts">PENDING</div></article>
  <article class="ws-card"><h3>Source Provenance</h3><div id="wsProvenance">PENDING</div></article>
  <article class="ws-card"><h3>Unavailable Sources</h3><div id="wsUnavailable">PENDING</div></article>
</section>
"""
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
    ['Snapshot status', String(data.status || 'unknown') + ' · ' + String(data.freshness || 'unknown')],
    ['Symbol', f.symbol || 'XAUUSD'],
    ['Bid / Ask', (tick.bid != null ? tick.bid : 'UNAVAILABLE') + ' / ' + (tick.ask != null ? tick.ask : 'UNAVAILABLE')],
    ['Spread', market.spread != null ? String(market.spread) : 'UNAVAILABLE'],
    ['Session', market.session || 'UNAVAILABLE'],
    ['Execution bar', f.execution_bar || 'UNAVAILABLE'],
    ['Context bar', f.context_bar || 'UNAVAILABLE']
  ]);
  var tfs = f.timeframes || {};
  renderKv('wsStructure', ['M15', (tfs.M15 && tfs.M15.status) || 'UNAVAILABLE'], ['H4', (tfs.H4 && tfs.H4.status) || 'UNAVAILABLE'], ['H1', 'UNAVAILABLE · not collected in v1'], ['D1', 'UNAVAILABLE · not collected in v1']);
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
  if (!pairs.length) { wsText('wsMacro', 'UNAVAILABLE — no fundamental inputs recorded in the latest snapshot.'); }
  else renderKv('wsMacro', pairs);
  wsText('wsProvenance', wsJson({ snapshot_id: snap.snapshot_id || 'UNAVAILABLE', bar_time_utc: snap.bar_time_utc || null, point_in_time: f.point_in_time || null, source_versions: f.source_versions || null }));
  wsText('wsUnavailable', 'H1 / D1 timeframes: UNAVAILABLE (not collected in v1). Real yields, USD index, ETF flows, COT, economic calendar and news feeds: NOT CONFIGURED in v1 data scope; no values are invented.');
}).catch(function (e) {
  wsText('wsMarketOverview', 'UNAVAILABLE — ' + String(e.message || e));
  wsText('wsStructure', 'UNAVAILABLE'); wsText('wsVolatility', 'UNAVAILABLE'); wsText('wsMacro', 'UNAVAILABLE');
});
wsFetch('/api/v1/intelligence/latest').then(function (data) {
  var status = String(data.status || 'unavailable').toUpperCase();
  var assessment = data.assessment || null;
  wsTone('wsIntelStatus', status === 'OK' && assessment && assessment.status === 'OK' ? 'purple' : (status === 'OK' ? 'amber' : 'neutral'));
  wsText('wsIntelStatus', status === 'OK' && assessment && assessment.status === 'OK' ? 'AI ACTIVE' : status.replace(/_/g, ' '));
  if (status === 'OK' && assessment && assessment.status === 'OK') {
    wsText('wsIntelSummary', assessment.summary || 'Assessment recorded without summary text.');
    wsText('wsIntelMeta', 'model ' + (assessment.model_id || 'n/a') + ' · prompt ' + (assessment.prompt_id || 'n/a') + ' · created ' + (assessment.created_at_utc || 'n/a') + ' · expires ' + (assessment.expires_at_utc || 'n/a'));
    var factors = assessment.factors || [];
    var pairs = factors.map(function (f) { return [String(f.name || f.factor || 'factor'), String(f.stance || f.direction || f.value || '—')]; });
    renderKv('wsRegime', pairs.length ? pairs : [['factors', 'UNAVAILABLE — no factors returned']]);
    wsText('wsConflicts', factors.length ? 'Review factor stances above; contradictions are never collapsed into one hidden score.' : 'UNAVAILABLE — no contradictory-evidence breakdown in this assessment.');
  } else {
    wsText('wsIntelSummary', 'AI INTELLIGENCE UNAVAILABLE — DETERMINISTIC ENGINE OPERATIONAL. ' + String(data.reason || status));
    wsText('wsIntelMeta', 'freshness ' + String(data.freshness || 'unknown') + ' · service ' + String((data.service && data.service.status) || 'unknown'));
    wsText('wsRegime', 'UNAVAILABLE — no current valid AI assessment.');
    wsText('wsConflicts', 'UNAVAILABLE — no current valid AI assessment.');
  }
}).catch(function (e) {
  wsTone('wsIntelStatus', 'red'); wsText('wsIntelStatus', 'UNAVAILABLE');
  wsText('wsIntelSummary', 'AI INTELLIGENCE UNAVAILABLE — DETERMINISTIC ENGINE OPERATIONAL. ' + String(e.message || e));
  wsText('wsRegime', 'UNAVAILABLE'); wsText('wsConflicts', 'UNAVAILABLE');
});
"""
    return _shell(
        "intelligence",
        "Market Intelligence",
        "OBSERVED DATA × AI INTERPRETATION",
        "Separate observed market facts from deterministic features, model interpretation and unavailable sources. No fabricated macro, news, regime or confidence values.",
        body,
        script,
    )


def _render_predictions() -> str:
    body = """
<section class="panel ws-panel">
  <div class="ws-head"><div><p class="ws-kicker">PREDICTION · SEPARATE FROM EXECUTION</p><h3 class="ws-title" style="font-size:18px">Forecast Workspace</h3></div><div class="ws-badges"><span class="intel-chip tone-neutral" id="wsPredStatus">PENDING</span><span class="intel-chip tone-neutral" id="wsCalibrationChip">PENDING</span></div></div>
  <p class="ws-sub" id="wsPredSummary">PENDING — loading baseline predictions. A correct forecast does not mean an entry was justified.</p>
</section>
<section class="ws-grid">
  <article class="ws-card" style="grid-column:1/-1"><h3>Current Horizon Predictions</h3><table class="ws-table"><thead><tr><th>Horizon</th><th>State</th><th>Up</th><th>Flat</th><th>Down</th><th>Direction</th><th>Expires</th></tr></thead><tbody id="wsPredRows"></tbody></table></article>
  <article class="ws-card"><h3>Calibration</h3><div id="wsCalibrationDetail">PENDING</div></article>
  <article class="ws-card"><h3>Model Metadata</h3><div id="wsPredictionMeta">PENDING</div></article>
  <article class="ws-card" style="grid-column:1/-1"><h3>Prediction History</h3><table class="ws-table"><thead><tr><th>Created</th><th>Horizon</th><th>Direction</th><th>Outcome</th><th>Model</th></tr></thead><tbody id="wsPredHistory"></tbody></table><p class="ws-note">Historical predictions are immutable in the prediction store. Unresolved or expired rows are shown as recorded, never rewritten.</p></article>
</section>
"""
    script = r"""
wsLoadVersion();
wsFetch('/api/v1/predictions/latest').then(function (data) {
  var status = String(data.status || 'unavailable').toUpperCase();
  wsTone('wsPredStatus', status === 'OK' ? 'green' : 'neutral'); wsText('wsPredStatus', status === 'OK' ? ('FRESH · ' + String(data.freshness || '')) : status);
  var rows = (data.predictions || []).map(function (p) {
    return ['h' + (p.horizon_bars == null ? '?' : p.horizon_bars), p.is_current === false ? 'EXPIRED' : String(p.status || 'OK'), wsPct(p.p_up), wsPct(p.p_flat), wsPct(p.p_down), p.planned_direction || '—', String(p.expires_at_utc || '—')];
  });
  wsSetRows('wsPredRows', rows);
  wsText('wsPredSummary', status === 'OK' ? ('Baseline predictions loaded (' + rows.length + ' rows). Calibration is reported separately below; this is not an execution instruction.') : (String(data.reason || 'No prediction data available.')));
  wsText('wsPredictionMeta', 'model: ' + ((data.predictions && data.predictions[0] && data.predictions[0].model_id) || 'UNAVAILABLE') + '\nreason: ' + String(data.reason || 'none'));
}).catch(function (e) { wsTone('wsPredStatus', 'red'); wsText('wsPredStatus', 'UNAVAILABLE'); wsText('wsPredSummary', String(e.message || e)); });
wsFetch('/api/v1/predictions/calibration').then(function (data) {
  var state = String(data.calibration_state || 'INSUFFICIENT_DATA').toUpperCase();
  wsTone('wsCalibrationChip', state === 'INSUFFICIENT_DATA' ? 'amber' : (state === 'RAW_UNCALIBRATED' ? 'amber' : 'green'));
  wsText('wsCalibrationChip', state);
  wsText('wsCalibrationDetail', 'state: ' + state + '\nresolved samples: ' + (data.sample_size == null ? 0 : data.sample_size) + ' / minimum ' + (data.min_samples == null ? 'n/a' : data.min_samples) + '\nhit rate: ' + (data.hit_rate == null ? 'UNAVAILABLE' : wsPct(data.hit_rate)) + '\n' + String(data.reason || 'Probabilities are never presented as calibrated below the minimum sample size.'));
}).catch(function (e) { wsText('wsCalibrationDetail', 'UNAVAILABLE — ' + String(e.message || e)); });
wsFetch('/api/v1/predictions/history?limit=20').then(function (data) {
  var rows = (data.predictions || data.history || []).map(function (p) {
    return [String(p.created_at_utc || '—'), 'h' + (p.horizon_bars == null ? '?' : p.horizon_bars), p.planned_direction || '—', String(p.outcome || p.status || 'PENDING'), String(p.model_id || '—')];
  });
  wsSetRows('wsPredHistory', rows);
}).catch(function (e) { wsSetRows('wsPredHistory', [['UNAVAILABLE', String(e.message || e), '', '', '']]); });
"""
    return _shell(
        "predictions",
        "Predictions",
        "FORECASTS · CALIBRATION · OUTCOMES",
        "A dedicated prediction workspace: directional horizons, probability distributions, calibration honesty, immutable history and outcomes, completely separate from executed trading decisions.",
        body,
        script,
    )


def _render_research() -> str:
    body = """
<section class="panel ws-panel">
  <div class="ws-head"><div><p class="ws-kicker">RESEARCH LABORATORY</p><h3 class="ws-title" style="font-size:18px">Reproducible Research Runs</h3></div><span class="intel-chip tone-neutral" id="wsResearchStatus">PENDING</span></div>
  <p class="ws-sub">Research is isolated from execution. Runs are immutable, as-of filtered and reproducible; small samples stay labelled INSUFFICIENT_DATA. Scheduled autonomous agents and hypothesis queues are not yet implemented and are shown honestly.</p>
</section>
<section class="ws-grid">
  <article class="ws-card" style="grid-column:1/-1"><h3>Recorded Runs</h3><ul class="ws-list" id="wsResearchRuns"><li>PENDING</li></ul></article>
  <article class="ws-card"><h3>Research Agents</h3><p>Strategy / indicator / macro / regime / prediction / performance / architecture agents: <span class="ws-pill">NOT YET EVALUATED</span></p><p>Current engine supports deterministic offline analyses: feature_summary, regime_analysis, feature_importance, walk_forward.</p></article>
  <article class="ws-card"><h3>Scheduled Review</h3><p>Periodic six-hour autonomous scheduling: <span class="ws-pill">UNAVAILABLE</span> — run via CLI/worker in this release.</p><pre class="ws-pre">python -m goldbot.research run --analysis feature_summary</pre></article>
</section>
"""
    script = r"""
wsLoadVersion();
wsFetch('/api/v1/research/runs?limit=25').then(function (data) {
  var runs = data.runs || [];
  wsTone('wsResearchStatus', 'green'); wsText('wsResearchStatus', String(data.status || 'OK').toUpperCase() + ' · ' + runs.length + ' runs');
  var list = wsEl('wsResearchRuns'); while (list.firstChild) list.removeChild(list.firstChild);
  if (!runs.length) { var li = document.createElement('li'); li.textContent = String(data.reason || 'No research runs recorded yet.'); list.appendChild(li); return; }
  runs.forEach(function (run) {
    var li = document.createElement('li');
    li.textContent = String(run.analysis || 'run') + ' · ' + String(run.status || 'unknown') + ' · ' + String(run.run_id || '') + (run.summary ? ' — ' + String(run.summary) : '') + (run.created_at_utc ? ' · ' + String(run.created_at_utc) : '');
    list.appendChild(li);
  });
}).catch(function (e) { wsTone('wsResearchStatus', 'red'); wsText('wsResearchStatus', 'UNAVAILABLE'); wsSetRows; var list = wsEl('wsResearchRuns'); while (list.firstChild) list.removeChild(list.firstChild); var li = document.createElement('li'); li.textContent = 'UNAVAILABLE — ' + String(e.message || e); list.appendChild(li); });
"""
    return _shell(
        "research",
        "Research Laboratory",
        "HYPOTHESES · EXPERIMENTS · REPRODUCIBILITY",
        "Expose the isolated research engine: immutable runs, analyses and honest gaps in autonomous scheduling and agent coverage.",
        body,
        script,
    )


def _render_policies() -> str:
    body = """
<section class="panel ws-panel">
  <div class="ws-head"><div><p class="ws-kicker">ADAPTIVE POLICIES · ADVISORY ONLY</p><h3 class="ws-title" style="font-size:18px">Active &amp; Shadow Policy Registry</h3></div><span class="intel-chip tone-neutral" id="wsPolicyStatus">PENDING</span></div>
  <p class="ws-sub">Policies may tune only explicitly permitted analytical parameters. Promotion requires shadow evidence and explicit human approval; AI actors are refused. Protected risk and execution parameters are immutable here.</p>
</section>
<section class="ws-grid">
  <article class="ws-card"><h3>Active Policy</h3><div class="ws-value" id="wsActivePolicy">PENDING</div><pre class="ws-pre" id="wsPolicyParams">PENDING</pre></article>
  <article class="ws-card"><h3>Protected Parameters (immutable)</h3><p class="ws-note">risk per trade, minimum-lot guard, leverage cap, daily-loss halt, max drawdown flatten/halt, kill switch, stop protection, execution mode, broker permissions, auto-execute authorizations, SL/TP and exit arbitration.</p></article>
  <article class="ws-card"><h3>Registered Policies</h3><table class="ws-table"><thead><tr><th>Policy</th><th>Status</th><th>Version</th></tr></thead><tbody id="wsPolicyList"></tbody></table></article>
  <article class="ws-card"><h3>Audit Events</h3><ul class="ws-list" id="wsPolicyEvents"><li>PENDING</li></ul></article>
</section>
"""
    script = r"""
wsLoadVersion();
wsFetch('/api/v1/policies').then(function (data) {
  var status = String(data.status || 'unavailable').toUpperCase();
  wsTone('wsPolicyStatus', status === 'OK' ? 'green' : 'neutral'); wsText('wsPolicyStatus', status);
  var active = data.active || null;
  if (status === 'OK' && active) {
    wsText('wsActivePolicy', active.policy_id || 'UNAVAILABLE');
    wsText('wsPolicyParams', wsJson(active.parameters || {}));
  } else {
    wsText('wsActivePolicy', 'NOT CONFIGURED'); wsText('wsPolicyParams', String(data.reason || 'No active policy found.'));
  }
  wsSetRows('wsPolicyList', (data.policies || []).map(function (p) { return [p.policy_id || '—', p.status || '—', p.version == null ? '—' : String(p.version)]; }));
  var ev = wsEl('wsPolicyEvents'); while (ev.firstChild) ev.removeChild(ev.firstChild);
  var events = data.events || [];
  if (!events.length) { var li = document.createElement('li'); li.textContent = 'No policy events recorded.'; ev.appendChild(li); }
  events.forEach(function (e) { var li = document.createElement('li'); li.textContent = String(e.event_type || 'event') + ' · ' + String(e.actor || '') + ' · ' + String(e.created_at_utc || e.at_utc || '') + (e.reason ? ' — ' + String(e.reason) : ''); ev.appendChild(li); });
}).catch(function (e) { wsTone('wsPolicyStatus', 'red'); wsText('wsPolicyStatus', 'UNAVAILABLE'); wsText('wsActivePolicy', 'UNAVAILABLE'); wsText('wsPolicyParams', String(e.message || e)); });
"""
    return _shell(
        "policies",
        "Adaptive Policies",
        "EXPERIMENTS · SHADOW EVALUATION · HUMAN PROMOTION",
        "Inspect the active policy, registered candidates, audit events and immutable risk boundaries. Automatic policy promotion and rollback UI remain TODO.",
        body,
        script,
    )


def _render_ai() -> str:
    body = """
<section class="panel ws-panel">
  <div class="ws-head"><div><p class="ws-kicker">AI &amp; MODELS · OPERATIONS</p><h3 class="ws-title" style="font-size:18px">AI Availability &amp; Gateway</h3></div><span class="intel-chip tone-neutral" id="wsAiState">PENDING</span></div>
  <p class="ws-banner" id="wsAiBanner">PENDING — loading AI configuration and gateway state.</p>
</section>
<section class="ws-grid">
  <article class="ws-card"><h3>Configured Provider</h3><div id="wsAiProvider">PENDING</div></article>
  <article class="ws-card"><h3>Last Connection Test</h3><div id="wsAiLastTest">PENDING</div></article>
  <article class="ws-card"><h3>Sanitized Gateway State</h3><div id="wsGateway">PENDING</div></article>
  <article class="ws-card"><h3>Actions</h3><div class="ws-actions"><button id="wsTestAiBtn" class="btn btn-primary" type="button">Test AI Connection</button><button id="wsRefreshAiBtn" class="btn btn-secondary" type="button">Refresh AI Panels</button><a class="btn btn-ghost" href="/settings">Open AI Settings</a></div><p class="ws-note">Harmless structured-output test request only. Refresh captures a snapshot and runs optional predictions/intelligence once when data is fresh; never touches the execution pathway.</p><pre class="ws-pre" id="wsTestResult">No test run from this page yet.</pre></article>
  <article class="ws-card"><h3>Model / Routing / Local Inference</h3><p>Task-to-model routing, multi-provider fallback, local model discovery and usage/cost controls are <span class="ws-pill">NOT YET EVALUATED</span> in this release. Current release supports one OpenAI-compatible provider profile configured in Settings.</p></article>
</section>
"""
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
  wsText('wsGateway', wsJson({ provider: gw.provider, model: gw.model, configured: gw.configured, api_key_present: gw.api_key_present, base_url_configured: gw.base_url_configured, kill_switch_engaged: gw.kill_switch_engaged, authority: g.execution_authority }));
}).catch(function (e) { wsText('wsGateway', 'UNAVAILABLE — ' + String(e.message || e)); });
var btn = wsEl('wsTestAiBtn');
btn.addEventListener('click', function () {
  btn.disabled = true; wsText('wsTestResult', 'Testing provider connectivity…');
  wsFetch('/api/v1/ai/test-connection', { method: 'POST', headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, body: '{}' })
    .then(function (data) { wsText('wsTestResult', String(data.status) + ' — ' + String(data.message || '') + (data.http_status ? ' · HTTP ' + data.http_status : '') + (data.latency_ms != null ? ' · ' + data.latency_ms + ' ms' : '')); loadSettings(); })
    .catch(function (e) { wsText('wsTestResult', 'TEST FAILED — ' + String(e.message || e)); })
    .then(function () { btn.disabled = false; });
});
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
    return _shell(
        "ai",
        "AI & Models",
        "PROVIDER STATUS · AUTHORITY BOUNDARY · DIAGNOSTICS",
        "AI availability and provider diagnostics, clearly separated from trading-engine availability. Full multi-provider routing, fallback, local models and budgeting remain on the TODO list.",
        body,
        script,
    )


def _render_performance() -> str:
    body = """
<section class="panel ws-panel">
  <div class="ws-head"><div><p class="ws-kicker">PERFORMANCE &amp; ANALYTICS</p><h3 class="ws-title" style="font-size:18px">Ledger Performance Snapshot</h3></div><span class="intel-chip tone-neutral" id="wsPerfStatus">PENDING</span></div>
  <p class="ws-sub">Values come from the read-only live ledger state. Metrics requiring closed-trade analytics that are not present in the current ledger are shown as UNAVAILABLE — never invented.</p>
</section>
<section class="ws-grid">
  <article class="ws-card"><h3>Equity</h3><div class="ws-value" id="wsEquity">—</div><p class="ws-note" id="wsEquityMeta">PENDING</p></article>
  <article class="ws-card"><h3>Daily P&amp;L</h3><div class="ws-value" id="wsPnl">—</div><p class="ws-note" id="wsPnlMeta">PENDING</p></article>
  <article class="ws-card"><h3>Drawdown</h3><div class="ws-value" id="wsDrawdown">—</div><p class="ws-note" id="wsDrawdownMeta">PENDING</p></article>
  <article class="ws-card"><h3>Activity Counts</h3><div id="wsCounts">PENDING</div></article>
  <article class="ws-card" style="grid-column:1/-1"><h3>Analytics Not Yet Available From Live State</h3><p class="ws-note">Win rate, profit factor, expectancy, Sharpe, Sortino, performance by regime/session/confidence, prediction calibration and AI-vs-deterministic agreement require a closed-trade analytics dataset/report and are <span class="ws-pill warn">UNAVAILABLE</span> here. The preserved static report dashboard (`python -m goldbot.dashboard`) remains the offline report surface.</p></article>
</section>
"""
    script = r"""
wsLoadVersion();
wsFetch('/api/state').then(function (payload) {
  var s = payload.state || payload;
  wsTone('wsPerfStatus', 'green'); wsText('wsPerfStatus', String(s.mode || 'unknown').toUpperCase());
  wsText('wsEquity', s.equity == null ? '—' : wsMoney(s.equity));
  wsText('wsEquityMeta', 'initial: ' + (s.initial_equity == null ? '—' : wsMoney(s.initial_equity)) + ' · final: ' + (s.final_equity == null ? '—' : wsMoney(s.final_equity)) + ' · curve points: ' + ((s.equity_curve || []).length));
  wsText('wsPnl', s.daily_pnl == null ? '—' : ((Number(s.daily_pnl) >= 0 ? '+' : '') + wsMoney(s.daily_pnl)));
  wsText('wsPnlMeta', 'daily halt: ' + (s.daily_halt ? 'ON' : 'off'));
  var dd = s.risk_state && s.risk_state.current_drawdown_pct;
  wsText('wsDrawdown', dd == null ? '—' : Number(dd).toFixed(2) + '%');
  wsText('wsDrawdownMeta', 'kill switch: ' + ((s.risk_state && s.risk_state.kill_switch) ? 'ENGAGED' : 'off') + ' · max DD halt: ' + (s.max_drawdown_halt ? 'ON' : 'off'));
  var c = s.counts || {};
  wsText('wsCounts', 'decisions: ' + (c.decisions == null ? '—' : c.decisions) + '\norders: ' + (c.orders == null ? '—' : c.orders) + '\nfills: ' + (c.fills == null ? '—' : c.fills) + '\nopen positions: ' + ((s.open_positions || []).length));
}).catch(function (e) { wsTone('wsPerfStatus', 'red'); wsText('wsPerfStatus', 'UNAVAILABLE'); wsText('wsEquityMeta', String(e.message || e)); });
"""
    return _shell(
        "performance",
        "Performance & Analytics",
        "LEDGER SNAPSHOT · HONEST GAPS",
        "Live performance context from read-only ledger state, with unavailable analytics explicitly labelled and the offline static report surface preserved.",
        body,
        script,
    )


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
