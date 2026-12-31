"""Premium trading-terminal markup, CSS and small behaviours for /live-trading.

This module only builds presentation markup. All live values are still written by
the shared client script in :mod:`goldbot.live_dashboard_ui` from the existing
read-only state/API contracts. No backend behaviour lives here.
"""

from __future__ import annotations

import html
from typing import Any


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


LT_CSS = r"""
/* ============================================================================
   Live Trading terminal redesign (scoped to body.lt-page)
   ========================================================================== */
body.lt-page{
  --lt-bg:#0B1020; --lt-side:#0E1325; --lt-card:#141B2D; --lt-surface:#171D30;
  --lt-border:#252D42; --lt-accent:#8B5CF6; --lt-accent2:#A78BFA;
  --lt-text:#F1F2F8; --lt-muted:#9298AB; --lt-pos:#34D399; --lt-neg:#F87171; --lt-warn:#FBBF24;
  background:
    radial-gradient(900px 460px at 10% -10%,color-mix(in srgb, var(--lt-accent) calc(.10 * 100%), transparent),transparent 60%),
    radial-gradient(700px 420px at 95% 0%,rgba(88,101,242,.07),transparent 55%),
    var(--lt-bg) !important;
  color:var(--lt-text);
}
body.lt-page .cq-sidebar{background:linear-gradient(180deg,var(--lt-inset),var(--lt-bg)) !important;border-right:1px solid var(--lt-border) !important;box-shadow:none !important}
body.lt-page .footer{background:rgba(14,19,37,.55) !important;border-color:var(--lt-border) !important;color:var(--lt-muted) !important}
body.lt-page .panel{background:var(--lt-card) !important;border:1px solid var(--lt-border) !important;border-radius:12px !important;box-shadow:0 8px 24px rgba(2,6,18,.35) !important;backdrop-filter:none !important}
body.lt-page .btn{box-shadow:none !important}
body.lt-page .btn-primary{background:var(--lt-accent) !important;border-color:var(--lt-accent) !important;color:#fff !important}
body.lt-page .btn-primary:hover{background:var(--lt-accent2) !important;border-color:var(--lt-accent2) !important}
body.lt-page .btn-secondary{background:var(--lt-surface) !important;border-color:var(--lt-border) !important;color:var(--lt-text) !important}
body.lt-page .btn-ghost{background:transparent !important;border-color:var(--lt-border) !important;color:var(--lt-text) !important}
body.lt-page .btn-ghost:hover,body.lt-page .btn-secondary:hover{border-color:var(--lt-accent) !important;color:#fff !important}
body.lt-page .btn-danger{background:color-mix(in srgb, var(--lt-neg) calc(.12 * 100%), transparent) !important;border-color:color-mix(in srgb, var(--lt-neg) calc(.4 * 100%), transparent) !important;color:var(--lt-neg) !important}
body.lt-page .btn-execute,body.lt-page .btn-kill-switch{background:var(--lt-surface) !important;border:1px solid var(--lt-border) !important;color:var(--lt-text) !important;box-shadow:none !important;animation:none !important}
body.lt-page .btn-execute.accept-ready{background:color-mix(in srgb, var(--lt-pos) calc(.14 * 100%), transparent) !important;border-color:color-mix(in srgb, var(--lt-pos) calc(.55 * 100%), transparent) !important;color:var(--lt-pos) !important}
body.lt-page .chip,body.lt-page .hdr-pill{background:var(--lt-surface) !important;border:1px solid var(--lt-border) !important;color:var(--lt-text) !important;border-radius:8px !important;box-shadow:none !important}
body.lt-page .chip-green{border-color:color-mix(in srgb, var(--lt-pos) calc(.4 * 100%), transparent) !important}
body.lt-page .chip-red{border-color:color-mix(in srgb, var(--lt-neg) calc(.45 * 100%), transparent) !important}
body.lt-page .chip-neutral{border-color:var(--lt-border) !important}
body.lt-page .badge{border-radius:6px !important;background:var(--lt-surface) !important;border:1px solid var(--lt-border) !important;color:var(--lt-muted) !important;font-size:10px;letter-spacing:.06em;text-transform:uppercase;padding:3px 8px}
body.lt-page .badge-green{color:var(--lt-pos) !important;border-color:color-mix(in srgb, var(--lt-pos) calc(.4 * 100%), transparent) !important}
body.lt-page .badge-warn{color:var(--lt-warn) !important;border-color:color-mix(in srgb, var(--lt-warn) calc(.4 * 100%), transparent) !important}
body.lt-page .badge-danger,body.lt-page .badge-red{color:var(--lt-neg) !important;border-color:color-mix(in srgb, var(--lt-neg) calc(.45 * 100%), transparent) !important}
body.lt-page .intel-chip{border-radius:6px !important;padding:2px 7px !important;font-size:9.5px !important;font-weight:700 !important;letter-spacing:.06em !important;background:var(--lt-surface) !important;border:1px solid var(--lt-border) !important;color:var(--lt-muted) !important}
body.lt-page .intel-chip.tone-green{color:var(--lt-pos) !important;border-color:color-mix(in srgb, var(--lt-pos) calc(.4 * 100%), transparent) !important}
body.lt-page .intel-chip.tone-amber{color:var(--lt-warn) !important;border-color:color-mix(in srgb, var(--lt-warn) calc(.4 * 100%), transparent) !important}
body.lt-page .intel-chip.tone-red{color:var(--lt-neg) !important;border-color:color-mix(in srgb, var(--lt-neg) calc(.45 * 100%), transparent) !important}
body.lt-page .intel-chip.tone-purple{color:var(--lt-accent2) !important;border-color:color-mix(in srgb, var(--lt-accent) calc(.45 * 100%), transparent) !important}

.lt-page .skip-link{position:absolute;left:-9999px;top:0;background:var(--lt-accent);color:#fff;padding:8px 12px;border-radius:8px;z-index:200}
.lt-page .skip-link:focus{left:12px;top:12px}
body.lt-page [hidden]{display:none !important}

/* ---- Top bar ---- */
.lt-topbar{position:sticky;top:0;z-index:90;display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap;padding:10px 20px;background:rgba(11,16,32,.94);border-bottom:1px solid var(--lt-border);backdrop-filter:blur(10px)}
.lt-topbar-left{display:flex;flex-direction:column;gap:2px;min-width:0;flex:0 0 auto}
.lt-topbar .lt-title{margin:0;font-size:18px;font-weight:700;letter-spacing:-.01em;color:var(--lt-text);white-space:nowrap}
.lt-topbar .lt-subtitle{margin:0;font-size:11px;color:var(--lt-muted);letter-spacing:.01em;white-space:nowrap}
.lt-topbar-mid,.lt-topbar .header-center{display:flex;align-items:center;justify-content:flex-start;gap:7px;flex-wrap:wrap;flex:1 1 auto;min-width:0}
.lt-topbar-right{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-left:auto;flex:0 0 auto}
.lt-topbar-right .controls{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.lt-topbar .override-toggle{background:var(--lt-surface) !important;border:1px solid var(--lt-border) !important;color:var(--lt-text) !important;border-radius:8px !important;box-shadow:none !important;font-size:11px !important;padding:6px 10px !important;min-height:34px}
.lt-topbar .override-toggle.on{color:var(--lt-warn) !important;border-color:color-mix(in srgb, var(--lt-warn) calc(.45 * 100%), transparent) !important;box-shadow:none !important}
.lt-topbar .bell-btn{background:var(--lt-surface);border:1px solid var(--lt-border);border-radius:8px;width:36px;height:34px;display:inline-flex;align-items:center;justify-content:center;color:var(--lt-text)}
.lt-topbar .bell-badge{background:var(--lt-accent);color:#fff}
.lt-topbar .bell-dropdown{background:var(--lt-card);border:1px solid var(--lt-border);color:var(--lt-text)}
.lt-topbar .chip,body.lt-page .hdr-pill{display:inline-flex;align-items:center;gap:6px;font-size:10.5px;padding:5px 9px;border-radius:8px;font-weight:600;white-space:nowrap}
.lt-topbar .chip-label,.lt-topbar .hdr-pill{color:var(--lt-muted)}
.lt-topbar .chip-value,.lt-topbar .hdr-pill b{color:var(--lt-text);font-weight:700}
.lt-chip{display:inline-flex;align-items:center;gap:6px;padding:5px 9px;border-radius:8px;background:var(--lt-surface);border:1px solid var(--lt-border);font-size:10.5px;color:var(--lt-muted);font-weight:600;white-space:nowrap}
.lt-chip .lt-dot{width:6px;height:6px;border-radius:50%;background:var(--lt-accent2)}
.lt-chip-demo{color:var(--lt-accent2);border-color:color-mix(in srgb, var(--lt-accent) calc(.4 * 100%), transparent);background:color-mix(in srgb, var(--lt-accent) calc(.10 * 100%), transparent)}
.lt-updated{font-size:10.5px;color:var(--lt-muted);white-space:nowrap}
.lt-updated b{color:var(--lt-text);font-weight:600}
.lt-icon-btn{display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:8px;background:var(--lt-surface);border:1px solid var(--lt-border);color:var(--lt-text);text-decoration:none}
.lt-icon-btn:hover{border-color:var(--lt-accent);color:#fff}
.lt-page .banner{border-radius:10px;margin:12px 20px 0;padding:10px 14px;font-size:12px}
.lt-page .halt-banner{display:none;margin:12px 20px 0}
.lt-page .halt-banner.armed{display:flex}
.lt-page .conn-banner{position:fixed;top:0;left:0;right:0;z-index:300}

/* ---- Three-part shell ---- */
.lt-shell{display:grid;grid-template-columns:minmax(0,1fr) 360px;grid-template-areas:"main rail";gap:16px;max-width:1760px;margin:16px auto 0;padding:0 20px;align-items:start}
.lt-main{grid-area:main;display:flex;flex-direction:column;gap:16px;min-width:0}
.lt-rail{grid-area:rail;display:flex;flex-direction:column;gap:14px;min-width:0}
.lt-card,.lt-rail-card{background:var(--lt-card);border:1px solid var(--lt-border);border-radius:12px;padding:18px;box-shadow:0 8px 24px rgba(2,6,18,.28);min-width:0}
.lt-rail-card{padding:16px}
.lt-card-head,.lt-rail-head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;flex-wrap:wrap}
.lt-eyebrow{margin:0 0 4px;font-size:10px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--lt-accent2)}
.lt-card-title{margin:0;font-size:15px;font-weight:700;letter-spacing:-.005em;color:var(--lt-text)}
.lt-card-sub,.lt-rail-sub{margin:5px 0 0;font-size:11.5px;line-height:1.5;color:var(--lt-muted)}
.lt-meta{margin:6px 0 0;font-size:10.5px;line-height:1.5;color:var(--lt-muted)}
#recommendationCard{padding:0;overflow:hidden}
.lt-rec-main-summary{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;cursor:pointer;list-style:none;padding:16px 18px}
.lt-rec-main-summary::-webkit-details-marker,.lt-rec-sub>summary::-webkit-details-marker{display:none}
.lt-rec-main-title .lt-card-title{display:inline-block}
.lt-rec-main-state{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.lt-rec-call{font-size:20px;font-weight:800;letter-spacing:.02em;line-height:1.1}
.lt-rec-call.tone-pass{color:#86efac}.lt-rec-call.tone-warn{color:#fcd34d}.lt-rec-call.tone-stale{color:#fca5a5}
.lt-rec-chevron{display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border:1px solid var(--lt-border);border-radius:50%;font-size:11px;color:var(--lt-muted);transition:transform .2s ease;flex:0 0 auto}
details[open]>summary .lt-rec-chevron{transform:rotate(180deg)}
.lt-rec-body{padding:0 18px 16px;border-top:1px solid var(--lt-border)}
.lt-rec-summary{font-size:11.5px;color:var(--lt-muted);line-height:1.5;padding-top:12px}
.lt-rec-reasons{border:1px solid rgba(245,158,11,.28);background:rgba(245,158,11,.07);border-radius:10px;padding:10px 12px;margin:10px 0 12px}
.lt-rec-reason-title{font-size:10px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#fcd34d;margin-bottom:5px}
.lt-rec-reasons ul{margin:0;padding-left:18px;font-size:11.5px;line-height:1.55;color:var(--lt-text)}
.lt-rec-sub{border:1px solid var(--lt-border);border-radius:10px;background:rgba(3,7,13,.28);margin-top:10px;overflow:hidden}
.lt-rec-sub>summary{display:flex;align-items:center;gap:10px;cursor:pointer;list-style:none;padding:10px 12px;background:rgba(148,163,184,.03)}
.lt-rec-sub-title{font-size:11px;font-weight:700;color:var(--lt-text)}
.lt-rec-sub-hint{flex:1;font-size:10px;color:var(--lt-muted)}
.lt-rec-sub-body{padding:0 12px 12px;border-top:1px solid var(--lt-border)}
.lt-rec-table-wrap{overflow-x:auto;border:1px solid var(--lt-border);border-radius:10px;margin-top:10px}
.lt-rec-table{width:100%;border-collapse:collapse;font-size:10.5px}
.lt-rec-table th{text-align:left;color:var(--lt-muted);font-weight:700;font-size:9px;text-transform:uppercase;letter-spacing:.05em;padding:7px 8px;border-bottom:1px solid var(--lt-border);white-space:nowrap}
.lt-rec-table td{padding:7px 8px;border-bottom:1px solid rgba(148,163,184,.1);vertical-align:top}
.lt-rec-table tr:last-child td{border-bottom:none}
.lt-rec-table .lt-meta{margin-top:2px;font-size:9.5px;line-height:1.35}
.rec-status{display:inline-block;border-radius:5px;padding:2px 6px;font-size:9px;font-weight:800;letter-spacing:.04em}
.rec-pass{color:#86efac;background:rgba(34,197,94,.12)}.rec-fail{color:#fca5a5;background:rgba(239,68,68,.12)}.rec-warn{color:#fcd34d;background:rgba(245,158,11,.12)}
.lt-chip-warn{color:#fcd34d;border-color:rgba(245,158,11,.35)}
@media (max-width:700px){.lt-rec-main-summary{align-items:flex-start}.lt-rec-main-state{width:100%}} 
.lt-info{display:inline-flex;align-items:center;justify-content:center;width:13px;height:13px;border-radius:50%;border:1px solid var(--lt-border);font-size:9px;color:var(--lt-muted);cursor:help;vertical-align:middle}

/* ---- Overview metrics ---- */
.lt-overview{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.lt-metric{background:var(--lt-card);border:1px solid var(--lt-border);border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:5px;min-width:0}
.lt-metric-label{font-size:10px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--lt-muted);display:flex;align-items:center;gap:5px}
.lt-metric-value{font-size:24px;font-weight:700;letter-spacing:-.02em;color:var(--lt-text);font-variant-numeric:tabular-nums;line-height:1.15;overflow-wrap:anywhere}
.lt-metric-sub{font-size:10.5px;color:var(--lt-muted);line-height:1.4;overflow-wrap:anywhere}
.lt-metric[data-tone="green"] .lt-metric-value{color:var(--lt-pos)}
.lt-metric[data-tone="red"] .lt-metric-value{color:var(--lt-neg)}
.lt-metric[data-tone="amber"] .lt-metric-value{color:var(--lt-warn)}

/* ---- Chart ---- */
.lt-page #chartCard{padding:18px !important}
.lt-chart-head{align-items:center;margin-bottom:12px}
.lt-instrument{display:flex;align-items:center;gap:10px;min-width:0}
.lt-instrument-badge{width:34px;height:34px;border-radius:9px;background:color-mix(in srgb, var(--lt-accent) calc(.14 * 100%), transparent);border:1px solid color-mix(in srgb, var(--lt-accent) calc(.35 * 100%), transparent);color:var(--lt-accent2);font-size:11px;font-weight:800;display:flex;align-items:center;justify-content:center;letter-spacing:.02em}
.lt-instrument-title{font-size:15px;font-weight:700;color:var(--lt-text);display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.lt-instrument-tag{font-size:10px;font-weight:600;color:var(--lt-muted);border:1px solid var(--lt-border);border-radius:5px;padding:1px 6px;text-transform:uppercase;letter-spacing:.06em}
.lt-instrument-sub{font-size:10.5px;color:var(--lt-muted);margin-top:2px}
.lt-price-block{display:flex;flex-direction:column;align-items:flex-end;gap:2px;font-variant-numeric:tabular-nums}
.lt-price-block strong{font-size:20px;font-weight:700;color:var(--lt-text);letter-spacing:-.01em}
.lt-price-change{font-size:11px;color:var(--lt-muted)}
.lt-price-change.pos{color:var(--lt-pos)}.lt-price-change.neg{color:var(--lt-neg)}
.lt-chart-toolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px}
.lt-tf-group{display:inline-flex;background:var(--lt-surface);border:1px solid var(--lt-border);border-radius:8px;padding:2px;gap:2px}
.lt-tf{appearance:none;background:transparent;border:none;color:var(--lt-muted);font:inherit;font-size:10.5px;font-weight:700;padding:4px 9px;border-radius:6px;cursor:pointer}
.lt-tf.active{background:color-mix(in srgb, var(--lt-accent) calc(.18 * 100%), transparent);color:var(--lt-accent2)}
.lt-tf:disabled{opacity:.45;cursor:not-allowed}
.lt-chart-badges{display:inline-flex;gap:6px;align-items:center}
.lt-page .chart-refresh-note{font-size:10.5px;color:var(--lt-muted)}
.lt-page .chart-refresh-note.fresh{color:var(--lt-pos)}
.lt-page .chart-refresh-note.stale{color:var(--lt-warn)}
.lt-chart-wrap{background:var(--lt-inset);border:1px solid var(--lt-border);border-radius:8px;padding:4px;overflow:hidden}
body.lt-page #priceChart{display:block;width:100% !important;height:360px !important;border-radius:8px !important;background:var(--lt-inset) !important;border:none !important}
.lt-chart-foot{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-top:10px;font-size:10.5px;color:var(--lt-muted)}

/* ---- Opportunity ---- */
.lt-page #opportunityCard{padding:18px !important}
.lt-opp-head{align-items:flex-start}
.lt-opp-score{display:flex;flex-direction:column;gap:4px;min-width:150px;align-items:flex-end}
.lt-opp-score-label{font-size:10px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--lt-muted)}
.lt-page #opportunityCard .signal-score{font-size:28px;font-weight:700;letter-spacing:-.02em;color:var(--lt-text);font-variant-numeric:tabular-nums;line-height:1}
.lt-page #opportunityCard .signal-label{display:none}
.lt-page #opportunityCard .signal-bar{width:140px;height:6px;background:var(--lt-inset);border-radius:999px;overflow:hidden;border:1px solid var(--lt-border)}
.lt-page #opportunityCard #signalBar{display:block;height:100%;background:linear-gradient(90deg,var(--lt-accent),var(--lt-accent2));border-radius:999px}
.lt-opp-threshold{font-size:10px;color:var(--lt-muted)}
.lt-page #opportunityCard .opportunity-body{display:flex;flex-direction:column;gap:12px;margin-top:14px}
.lt-page #opportunityCard .opportunity-meta{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:0}
.lt-page #opportunityCard .opportunity-meta>div{border:1px solid var(--lt-border);border-radius:10px;background:var(--lt-surface);padding:10px 12px;min-width:0}
.lt-page #opportunityCard .opportunity-meta dt{font-size:9.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--lt-muted);display:flex;align-items:center;gap:4px}
.lt-page #opportunityCard .opportunity-meta dd{margin:4px 0 0;font-size:13px;font-weight:700;color:var(--lt-text);font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.lt-opp-status-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.lt-status-cell{border:1px solid var(--lt-border);border-radius:10px;background:rgba(23,29,48,.55);padding:10px 12px;display:flex;flex-direction:column;gap:4px;min-width:0}
.lt-status-cell span{font-size:9.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--lt-muted)}
.lt-status-cell strong{font-size:12px;font-weight:600;color:var(--lt-text);line-height:1.4;overflow-wrap:anywhere}
.lt-status-cell strong.pos{color:var(--lt-pos)}.lt-status-cell strong.warn{color:var(--lt-warn)}.lt-status-cell strong.neg{color:var(--lt-neg)}
.lt-page #opportunityCard .opportunity-actions{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end;align-items:center}
.lt-page #opportunityCard .hint{font-size:10.5px;color:var(--lt-muted);line-height:1.5;margin:0}
.lt-opp-reason{margin:0;padding:9px 11px;border-left:2px solid var(--lt-accent);background:color-mix(in srgb, var(--lt-accent) calc(.07 * 100%), transparent);border-radius:0 8px 8px 0;font-size:11.5px;line-height:1.5;color:var(--lt-text)}

/* ---- Active positions ---- */
.lt-page #liveTradesCard{padding:18px !important}
.lt-page #liveTradesCard .chart-header,.lt-page #liveTradesCard .lt-card-head{align-items:center;margin-bottom:12px}
.lt-page #liveTradesList.live-trades{display:block !important}
.lt-pos-table{display:flex;flex-direction:column;gap:6px}
.lt-pos-head,.trade-row{display:grid;grid-template-columns:1.1fr 1.5fr .8fr .9fr .9fr .9fr .9fr 1fr 1fr .9fr auto;gap:10px;align-items:center}
.lt-pos-head{padding:6px 10px;font-size:9.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--lt-muted);font-weight:700}
.lt-page #liveTradesList .trade-row{padding:10px 10px;border:1px solid var(--lt-border);border-radius:10px;background:var(--lt-surface);font-size:11.5px;color:var(--lt-text);font-variant-numeric:tabular-nums;transition:border-color .16s ease}
.lt-page #liveTradesList .trade-row.win{border-color:color-mix(in srgb, var(--lt-pos) calc(.25 * 100%), transparent)}
.lt-page #liveTradesList .trade-row.loss{border-color:color-mix(in srgb, var(--lt-neg) calc(.25 * 100%), transparent)}
.lt-cell{min-width:0;overflow-wrap:anywhere}
.lt-dir{font-weight:700}
.lt-dir small{display:block;font-weight:500;font-size:9.5px;color:var(--lt-muted);letter-spacing:.02em}
.lt-dir.long{color:var(--lt-pos)}.lt-dir.short{color:var(--lt-neg)}
.lt-page .pnl-positive{color:var(--lt-pos);font-weight:700}
.lt-page .pnl-negative{color:var(--lt-neg);font-weight:700}
.lt-badge{display:inline-block;border:1px solid var(--lt-border);border-radius:5px;padding:1px 6px;font-size:9.5px;font-weight:700;color:var(--lt-text);text-transform:uppercase;letter-spacing:.05em}
.lt-page .exit-trade-btn{background:color-mix(in srgb, var(--lt-neg) calc(.1 * 100%), transparent);border:1px solid color-mix(in srgb, var(--lt-neg) calc(.35 * 100%), transparent);color:var(--lt-neg);border-radius:7px;padding:5px 9px;font:inherit;font-size:10px;font-weight:700;letter-spacing:.04em;cursor:pointer;white-space:nowrap}
.lt-page .exit-trade-btn:hover{background:color-mix(in srgb, var(--lt-neg) calc(.2 * 100%), transparent);color:#fff}
.lt-empty{padding:18px;border:1px dashed var(--lt-border);border-radius:10px;text-align:center;color:var(--lt-muted);font-size:12px}

/* ---- Records & tabs ---- */
.lt-page #evidenceGrid{display:block !important;grid-template-columns:none !important;padding:18px !important}
.lt-page #evidenceGrid .evidence-aggregate{grid-column:auto !important}
.lt-tabs{display:inline-flex;gap:2px;padding:3px;background:var(--lt-surface);border:1px solid var(--lt-border);border-radius:9px;flex-wrap:wrap}
.lt-tab{appearance:none;background:transparent;border:none;color:var(--lt-muted);font:inherit;font-size:10.5px;font-weight:600;padding:6px 10px;border-radius:6px;cursor:pointer;white-space:nowrap}
.lt-tab:hover{color:var(--lt-text)}
.lt-tab.active{background:color-mix(in srgb, var(--lt-accent) calc(.18 * 100%), transparent);color:var(--lt-accent2)}
.lt-tab-pane{margin-top:12px}
.lt-tab-pane[hidden]{display:none}
.lt-page #evidenceGrid .evidence-item{display:flex;flex-direction:column;gap:8px;border:1px solid var(--lt-border);border-radius:10px;background:rgba(23,29,48,.5);padding:12px 14px;min-width:0}
.lt-page #evidenceGrid .evidence-item dt{font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:var(--lt-muted);font-weight:700;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.lt-page #evidenceGrid .evidence-item dd{margin:0;overflow-wrap:anywhere}
.lt-page #latestDecisions{display:flex;flex-direction:column;gap:4px;max-height:132px;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain}
.lt-page #latestDecisions .pill{display:block;flex:0 0 auto;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lt-page .evidence-aggregate{margin-top:10px}
.lt-page #positionAggregate{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px}
.lt-page .agg-tile{display:flex;flex-direction:column;gap:2px;border:1px solid var(--lt-border);border-radius:8px;background:var(--lt-surface);padding:8px 10px;font-size:11px}
.lt-page .agg-k{font-size:9px;letter-spacing:.08em;text-transform:uppercase;color:var(--lt-muted)}
.lt-page .agg-v{font-weight:700;color:var(--lt-text)}
.lt-page .agg-tile.ok .agg-v{color:var(--lt-pos)}.lt-page .agg-tile.warn .agg-v{color:var(--lt-warn)}
.lt-page .pill{display:inline-block;border:1px solid var(--lt-border);border-radius:6px;background:var(--lt-surface);padding:3px 8px;font-size:10.5px;color:var(--lt-text);font-variant-numeric:tabular-nums}
.lt-page .evidence-line{border:1px solid var(--lt-border);border-radius:8px;background:var(--lt-surface);padding:8px 10px;margin-top:6px}
.lt-page .position-line{margin-top:8px}
.lt-page .position-row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.lt-page .position-actions{display:inline-flex;gap:6px}
.lt-page .trace-btn,.lt-page .trace-dl{border:1px solid var(--lt-border);background:var(--lt-card);color:var(--lt-text);border-radius:6px;padding:3px 8px;font:inherit;font-size:10px;font-weight:600;cursor:pointer}
.lt-page .trace-btn:hover,.lt-page .trace-dl:hover{border-color:var(--lt-accent);color:#fff}
.lt-page .trace-panel{margin-top:8px;border-top:1px solid var(--lt-border);padding-top:8px;font-size:11px}
.lt-page .trace-steps{margin:0;padding-left:16px;display:flex;flex-direction:column;gap:4px}
.lt-page .trace-step{display:flex;gap:8px;flex-wrap:wrap}
.lt-page .trace-key{font-weight:700;color:var(--lt-accent2)}.lt-page .trace-time,.lt-page .trace-detail{color:var(--lt-muted)}

/* ---- System activity & diagnostics ---- */
.lt-activity{padding:18px}
.lt-agent-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin-top:14px}
.lt-agent-grid .node{position:relative;border:1px solid var(--lt-border);border-radius:10px;background:var(--lt-surface);padding:11px 12px 11px 30px;min-width:0;display:flex;flex-direction:column;gap:4px}
.lt-agent-grid .node::before{content:"";position:absolute;left:12px;top:15px;width:8px;height:8px;border-radius:50%;background:var(--lt-muted)}
.lt-agent-grid .node.node-ok::before{background:var(--lt-pos)}
.lt-agent-grid .node.node-wait::before{background:var(--lt-warn)}
.lt-agent-grid .node.node-fail::before{background:var(--lt-neg)}
.lt-agent-name{font-size:12px;font-weight:700;color:var(--lt-text)}
.lt-agent-grid .kv{display:flex;justify-content:space-between;gap:8px;font-size:10.5px;color:var(--lt-muted);line-height:1.45}
.lt-agent-grid .kv span:last-child{color:var(--lt-text);text-align:right;overflow-wrap:anywhere}
.lt-agent-desc{font-size:10px;color:var(--lt-muted);line-height:1.45;margin-top:2px}
.lt-page #terminalSection{background:var(--lt-card);border:1px solid var(--lt-border);border-radius:12px;padding:0;overflow:hidden}
.lt-page #terminalSection>summary{list-style:none;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 18px;user-select:none}
.lt-page #terminalSection>summary::-webkit-details-marker{display:none}
.lt-page #terminalSection>summary::after{content:"▾";color:var(--lt-muted);font-size:12px;transition:transform .15s ease}
.lt-page #terminalSection[open]>summary::after{transform:rotate(180deg)}
.lt-diag-title{display:block;font-size:13px;font-weight:700;color:var(--lt-text)}
.lt-diag-body{padding:0 18px 16px;border-top:1px solid var(--lt-border)}
.lt-diag-body .status-rail{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
.lt-page #terminal{background:var(--lt-inset);border:1px solid var(--lt-border);border-radius:8px;padding:12px;max-height:280px;overflow:auto;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11px;line-height:1.55;color:var(--lt-text);white-space:pre-wrap;word-break:break-word}
.lt-page #terminal .line{display:block}
.lt-page #terminal .line-error{color:var(--lt-neg)}
.lt-page #terminal .line-warn{color:var(--lt-warn)}
.lt-diag-body .terminal-footer{display:flex;align-items:center;gap:10px;margin-top:10px;font-size:10.5px;color:var(--lt-muted)}

/* ---- Right rail: sentiment ---- */
.lt-sentiment{display:flex;gap:12px;align-items:stretch;margin-top:12px;flex-wrap:wrap}
.lt-sentiment>div:first-child{flex:1 1 130px;min-width:120px}
.lt-sentiment-label{display:block;font-size:20px;font-weight:700;letter-spacing:-.01em;line-height:1.1;color:var(--lt-text)}
.lt-sentiment-label.pos{color:var(--lt-pos)}.lt-sentiment-label.neg{color:var(--lt-neg)}.lt-sentiment-label.neutral{color:var(--lt-text)}
.lt-sentiment-note{display:block;margin-top:4px;font-size:10.5px;line-height:1.45;color:var(--lt-muted)}
.lt-sentiment-gauge{flex:1 1 150px;min-width:140px;display:flex;flex-direction:column;justify-content:center;gap:5px}
.lt-gauge-track{display:block;height:8px;border-radius:999px;background:var(--lt-inset);border:1px solid var(--lt-border);overflow:hidden}
.lt-gauge-fill{display:block;height:100%;width:50%;border-radius:999px;background:var(--lt-accent);transition:width .3s ease}
.lt-gauge-fill.pos{background:var(--lt-pos)}.lt-gauge-fill.neg{background:var(--lt-neg)}.lt-gauge-fill.neutral{background:var(--lt-accent2)}
.lt-gauge-axis{display:flex;justify-content:space-between;font-size:9px;color:var(--lt-muted);font-style:normal}
.lt-gauge-axis i{font-style:normal}
.lt-kv-row{display:flex;justify-content:space-between;gap:10px;align-items:center;margin-top:12px;padding-top:10px;border-top:1px solid var(--lt-border);font-size:11px;color:var(--lt-muted)}
.lt-kv-row .eq-value{color:var(--lt-text);font-weight:700;font-variant-numeric:tabular-nums}
.lt-ai-summary{margin-top:12px;padding:11px 12px;border:1px solid var(--lt-border);border-radius:10px;background:var(--lt-surface)}
.lt-ai-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px}
.lt-ai-summary-text{margin:0;font-size:11.5px;line-height:1.55;color:var(--lt-text);white-space:pre-wrap;overflow-wrap:anywhere}
.lt-page .intel-list{list-style:none;margin:6px 0 0;padding:0;display:flex;flex-direction:column;gap:4px}
.lt-page .intel-row{display:flex;justify-content:space-between;gap:8px;font-size:10.5px;line-height:1.45;padding:3px 0;border-bottom:1px solid rgba(37,45,66,.6)}
.lt-page .intel-row:last-child{border-bottom:none}
.lt-page .intel-key{color:var(--lt-muted);overflow-wrap:anywhere}
.lt-page .intel-val{color:var(--lt-text);text-align:right;overflow-wrap:anywhere}

/* ---- Right rail: decision manager ---- */
.lt-page #managerCard{display:flex !important;flex-direction:column !important;align-items:stretch !important;gap:10px !important;min-height:0 !important;height:auto !important;padding:16px !important;border-radius:12px !important;background:var(--lt-card) !important;border:1px solid var(--lt-border) !important;box-shadow:0 8px 24px rgba(2,6,18,.28) !important;text-align:left !important;overflow:visible !important;perspective:none !important}
.lt-page #managerCard .orb-toast{position:static !important;align-self:flex-start}
.lt-manager-result{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;width:100%;text-align:center;padding-top:2px}
.lt-page #managerCard .lt-manager-result .manager-label{font-size:8px !important;letter-spacing:.14em !important;color:var(--lt-muted) !important;margin:0 !important;line-height:1.1 !important;text-shadow:none !important}
.lt-page #managerCard .lt-manager-result .manager-decision{font-size:18px !important;font-weight:800 !important;line-height:1.15 !important;max-width:none;margin:0 !important;letter-spacing:.01em !important;text-align:center;overflow-wrap:anywhere;text-shadow:none !important}
.lt-page #managerCard .lt-manager-result .manager-status{font-size:8px !important;letter-spacing:.08em !important;color:var(--lt-muted) !important;margin:0 !important;line-height:1.1 !important;text-shadow:none !important}
.lt-page #managerCard .lt-orb-center{display:flex;justify-content:center;align-items:center;width:100%}
.lt-page #managerCard .manager-orb-wrap{position:relative !important;width:160px !important;height:160px !important;min-width:160px;justify-self:center !important;align-self:center !important;margin:0 auto !important}
.lt-page #managerCard .manager-orb-svg{width:160px !important;height:160px !important}
.lt-page #managerCard .orb-aura{inset:22px !important;opacity:.28 !important;filter:blur(10px) !important;background:radial-gradient(circle at 50% 45%,color-mix(in srgb,var(--lt-accent) 28%,transparent),transparent 64%) !important;animation:none !important}
.lt-page #managerCard .upstream-line{position:static !important;justify-content:flex-start !important;max-width:none !important;padding-top:8px;border-top:1px solid var(--lt-border);font-size:10px !important;color:var(--lt-muted)}
.lt-page #managerCard .cycle-progress{position:static !important;justify-content:flex-start !important;max-width:none !important;font-size:10px !important}
.lt-page #managerCard .cycle-label{color:var(--lt-accent2)}
.lt-page #managerCard .anatomy{width:100% !important;background:transparent !important;border:none !important;padding:0 !important;border-radius:0 !important}
.lt-page #anatomyPanel .anatomy-title-row{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:4px}
.lt-page #anatomyPanel .anatomy-title{margin:0;font-size:12px;font-weight:700;color:var(--lt-text)}
.lt-page #anatomyPanel .anatomy-stamp{font-size:9.5px;color:var(--lt-muted)}
.lt-page #anatomyPanel .anatomy-legend{margin:0 0 10px;font-size:9.5px;line-height:1.45;color:var(--lt-muted)}
.lt-dm-list{display:flex;flex-direction:column;gap:10px}
.lt-dm-row{border:1px solid var(--lt-border);border-radius:10px;background:var(--lt-surface);padding:10px 11px;display:flex;flex-direction:column;gap:6px}
.lt-dm-head{display:flex;justify-content:space-between;align-items:center;gap:8px}
.lt-dm-name{font-size:11px;font-weight:700;color:var(--lt-text)}
.lt-page #anatomyPanel .anat-word{font-size:9.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--lt-muted)}
.lt-page #anatomyPanel .anat-word.ok{color:var(--lt-pos)}
.lt-page #anatomyPanel .anat-word.warn{color:var(--lt-warn)}
.lt-page #anatomyPanel .anat-word.bad{color:var(--lt-neg)}
.lt-page #anatomyPanel .anatomy-track{display:block;position:relative;height:6px;border-radius:999px;background:var(--lt-inset);overflow:hidden;border:1px solid var(--lt-border)}
.lt-page #anatomyPanel .anatomy-fill{display:block;height:100%;width:0;background:var(--lt-pos);border-radius:999px;transition:width .25s ease}
.lt-page #anatomyPanel .anatomy-fill.warn{background:var(--lt-neg)}
.lt-page #anatomyPanel .anatomy-center-fill{display:block;position:absolute;top:0;height:100%;border-radius:999px}
.lt-page #anatomyPanel .lt-dm-foot{display:flex;justify-content:space-between;gap:8px;align-items:baseline}
.lt-page #anatomyPanel .anat-cap{font-size:9.5px;color:var(--lt-muted);line-height:1.4}
.lt-page #anatomyPanel .anat-num{font-size:10.5px;font-weight:700;color:var(--lt-text);font-variant-numeric:tabular-nums;white-space:nowrap}
.lt-page #anatomyPanel .anat-num.ok{color:var(--lt-pos)}.lt-page #anatomyPanel .anat-num.warn{color:var(--lt-warn)}
.lt-page #anatomyPanel .anatomy-line.anatomy-blocker{display:flex;align-items:center;gap:8px;margin-top:2px;font-size:10px;color:var(--lt-muted)}
.lt-page #anatomyPanel .anatomy-blocker .anatomy-track{flex:1;height:1px;border:none;background:var(--lt-border);border-radius:0}
.lt-page #anatomyPanel .anatomy-blocker .anatomy-value{font-weight:700;color:var(--lt-muted);overflow-wrap:anywhere;text-align:right}
.lt-page #anatomyPanel .anatomy-blocker.block .anatomy-value{color:var(--lt-warn)}
.lt-details{margin-top:10px;border-top:1px solid var(--lt-border);padding-top:9px}
.lt-details>summary{cursor:pointer;font-size:10.5px;font-weight:600;color:var(--lt-text);list-style:none;display:flex;justify-content:space-between;gap:8px;align-items:center}
.lt-details>summary::-webkit-details-marker{display:none}
.lt-details>summary::after{content:"+";color:var(--lt-muted)}
.lt-details[open]>summary::after{content:"−"}
.lt-details[open]>summary{margin-bottom:8px}
.lt-page .anatomy-context-grid{display:grid;grid-template-columns:1fr;gap:8px;margin-top:8px}
.lt-page .anatomy-context-card{border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-surface);padding:9px 10px;min-width:0}
.lt-page .anatomy-context-label{font-size:9px;text-transform:uppercase;letter-spacing:.08em;color:var(--lt-muted);font-weight:700}
.lt-page .anatomy-context-value{margin-top:3px;font-size:11px;font-weight:700;color:var(--lt-text)}
.lt-page .anatomy-context-detail{margin-top:2px;font-size:10px;line-height:1.45;color:var(--lt-muted);overflow-wrap:anywhere}

/* ---- Right rail: execution status ---- */
.lt-exec-status{margin-top:12px}
.lt-exec-headline{font-size:12.5px;font-weight:700;color:var(--lt-text);line-height:1.35}
.lt-exec-headline.pos{color:var(--lt-pos)}.lt-exec-headline.warn{color:var(--lt-warn)}.lt-exec-headline.neg{color:var(--lt-neg)}.lt-exec-headline.neutral{color:var(--lt-text)}
.lt-exec-detail{margin:4px 0 0;font-size:10.5px;line-height:1.5;color:var(--lt-muted);overflow-wrap:anywhere}
.lt-chip-row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.lt-page #executionStatusCard .upstream-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:10px;font-size:10.5px;color:var(--lt-muted)}
.lt-page #executionStatusCard .cycle-progress{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap;margin-top:6px;font-size:10px;color:var(--lt-muted)}
.lt-page #executionStatusCard .cycle-label{color:var(--lt-accent2);font-weight:700;letter-spacing:.08em}
.lt-page #executionStatusCard .up-dot{width:7px;height:7px;border-radius:50%;background:var(--lt-muted);display:inline-block}
.lt-page #executionStatusCard .up-dot.live{background:var(--lt-pos)}
.lt-page #executionStatusCard .up-dot.stale{background:var(--lt-warn)}
.lt-page #executionStatusCard .up-dot.idle{background:var(--lt-muted)}
.lt-kv{margin:12px 0 0;padding:0;display:flex;flex-direction:column;gap:0;border-top:1px solid var(--lt-border)}
.lt-kv>div{display:flex;justify-content:space-between;gap:10px;align-items:baseline;padding:7px 0;border-bottom:1px solid rgba(37,45,66,.6);font-size:10.5px}
.lt-kv>div:last-child{border-bottom:none}
.lt-kv dt{color:var(--lt-muted)}
.lt-kv dd{margin:0;text-align:right;color:var(--lt-text);font-weight:600;overflow-wrap:anywhere}
.lt-page .eq-value.ok{color:var(--lt-pos)}.lt-page .eq-value.warn{color:var(--lt-warn)}.lt-page .eq-value.muted{color:var(--lt-muted)}

/* ---- Right rail: strategies ---- */
.lt-strategy{margin-top:12px;padding:12px;border:1px solid var(--lt-border);border-radius:10px;background:var(--lt-surface)}
.lt-strategy-name{font-size:12.5px;font-weight:700;color:var(--lt-text)}
.lt-strategy-meta{margin:5px 0 0;font-size:11px;line-height:1.5;color:var(--lt-text);overflow-wrap:anywhere}
.lt-strategy-note{margin:4px 0 0;font-size:10.5px;line-height:1.45;color:var(--lt-muted)}
.lt-strategy-tags{display:flex;gap:6px;flex-wrap:wrap;margin-top:9px}
.lt-tag{font-size:9.5px;border:1px solid var(--lt-border);border-radius:5px;padding:2px 6px;color:var(--lt-muted);background:var(--lt-card)}
.lt-strategy-actions{margin-top:10px}
.lt-link-btn{color:var(--lt-accent2);font-size:11px;font-weight:600;text-decoration:none}
.lt-link-btn:hover{color:#fff;text-decoration:underline}

/* ---- Responsive ---- */
@media (max-width:1320px){
  .lt-shell{grid-template-columns:minmax(0,1fr) 320px}
  .lt-overview{grid-template-columns:repeat(2,minmax(0,1fr))}
  .lt-page #opportunityCard .opportunity-meta{grid-template-columns:repeat(2,minmax(0,1fr))}
  .lt-opp-status-grid{grid-template-columns:1fr}
}
@media (max-width:1200px){
  .lt-shell{grid-template-columns:minmax(0,1fr);grid-template-areas:"main" "rail";max-width:1100px}
  .lt-rail{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}
}
@media (max-width:1499px){
  .lt-pos-head{display:none}
  .lt-page #liveTradesList .trade-row{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 14px;padding:12px;margin-bottom:8px}
  .lt-page #liveTradesList .trade-row .lt-cell{display:flex;justify-content:space-between;gap:8px;align-items:baseline;text-align:right}
  .lt-page #liveTradesList .trade-row .lt-cell::before{content:attr(data-label);color:var(--lt-muted);font-size:9.5px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;text-align:left;flex:0 0 auto}
  .lt-page #liveTradesList .trade-row .lt-actions{grid-column:1/-1;margin-top:4px}
  .lt-page #liveTradesList .trade-row .lt-actions::before{display:none}
  .lt-page #liveTradesList .trade-row .lt-actions .exit-trade-btn{width:100%}
  .lt-dir small{display:inline;margin-left:4px}
}
@media (max-width:900px){
  .lt-topbar{position:sticky;top:0;padding:8px 12px;gap:6px}
  .lt-topbar .lt-subtitle{display:none}
  .lt-topbar .lt-updated{display:none}
  .lt-topbar .lt-chip,.lt-topbar .hdr-pill,.lt-topbar .chip{padding:4px 7px !important;font-size:9.5px !important}
  .lt-shell{padding:0 12px;margin-top:12px}
  .lt-rail{grid-template-columns:1fr}
  body.lt-page #priceChart{height:280px !important}
  .lt-card,.lt-rail-card,.lt-activity{padding:14px}
  .lt-page .banner,.lt-page .halt-banner{margin:10px 12px 0}
}
@media (max-width:640px){
  .lt-topbar #installPwaBtn{display:none !important}
  .lt-overview{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  .lt-metric{padding:11px 12px}
  .lt-metric-value{font-size:19px}
  .lt-topbar-mid,.lt-topbar .header-center{order:3;flex-basis:100%}
  .lt-topbar-right{margin-left:0;order:2;flex:1 1 auto;justify-content:flex-end}
  .lt-opp-score{align-items:flex-start}
  .lt-page #opportunityCard .opportunity-meta{grid-template-columns:1fr 1fr}
  .lt-page #opportunityCard .opportunity-actions{justify-content:stretch}
  .lt-page #opportunityCard .opportunity-actions .btn{flex:1 1 auto}
  .lt-agent-grid{grid-template-columns:1fr}
  body.lt-page #priceChart{height:240px !important}
  .lt-chart-foot{flex-direction:column;gap:2px}
}
@media (prefers-reduced-motion:reduce){
  .lt-page *{transition:none !important;animation:none !important}
}"""

LT_JS = r"""
(function () {
  var tabs = document.querySelectorAll('#evidenceGrid .lt-tab');
  var panes = document.querySelectorAll('#evidenceGrid .lt-tab-pane');
  if (!tabs.length || !panes.length) { return; }
  Array.prototype.forEach.call(tabs, function (btn) {
    btn.addEventListener('click', function () {
      var name = btn.getAttribute('data-lt-tab');
      Array.prototype.forEach.call(tabs, function (b) {
        var on = b === btn;
        b.classList.toggle('active', on);
        b.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      Array.prototype.forEach.call(panes, function (pane) {
        var show = pane.getAttribute('data-lt-pane') === name;
        pane.hidden = !show;
        pane.classList.toggle('active', show);
      });
    });
  });
})();
"""


_ORB_SVG = """<svg class="manager-orb-svg" id="orbSvg" viewBox="0 0 230 230" width="72" height="72" aria-hidden="true">
          <defs>
            <radialGradient id="orbCore" cx="42%" cy="38%" r="62%">
              <stop offset="0%" stop-color="#fdf4ff"/>
              <stop offset="35%" stop-color="#c084fc"/>
              <stop offset="70%" stop-color="#7c3aed"/>
              <stop offset="100%" stop-color="#12051f"/>
            </radialGradient>
            <linearGradient id="orbHighlight" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#ffffff" stop-opacity=".9"/>
              <stop offset="45%" stop-color="#ffffff" stop-opacity="0"/>
            </linearGradient>
            <linearGradient id="orbEnergyGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#22d3ee"/>
              <stop offset="55%" stop-color="#f6c453"/>
              <stop offset="100%" stop-color="#a855f7"/>
            </linearGradient>
          </defs>
          <circle class="orb-halo" cx="115" cy="115" r="98" fill="none" stroke="rgba(34,211,238,.18)" stroke-width="10"/>
          <circle class="sonar sonar-b" cx="115" cy="115" r="46" fill="none"/>
          <circle class="sonar sonar-a" cx="115" cy="115" r="46" fill="none"/>
          <circle class="orb-ring orb-ring-1" cx="115" cy="115" r="106" fill="none" stroke="rgba(168,85,247,.32)" stroke-width="1.5" stroke-dasharray="5 13"/>
          <circle class="orb-ring orb-ring-2" cx="115" cy="115" r="86" fill="none" stroke="rgba(34,211,238,.30)" stroke-width="1.2" stroke-dasharray="2 9"/>
          <circle class="orb-ring orb-ring-3" cx="115" cy="115" r="63" fill="none" stroke="rgba(251,191,36,.38)" stroke-width="1.4" stroke-dasharray="18 10"/>
          <ellipse class="orb-lat" cx="115" cy="115" rx="88" ry="26" fill="none" stroke="rgba(34,211,238,.22)" stroke-width="1" transform="rotate(-18 115 115)"/>
          <ellipse class="orb-lat" cx="115" cy="115" rx="70" ry="20" fill="none" stroke="rgba(246,196,83,.22)" stroke-width="1" transform="rotate(24 115 115)"/>
          <circle class="orb-body" cx="115" cy="115" r="46" fill="url(#orbCore)"/>
          <circle class="orb-energy" cx="115" cy="115" r="52" fill="none" stroke="url(#orbEnergyGrad)" stroke-width="2" stroke-dasharray="42 160" stroke-linecap="round"/>
          <circle class="orb-glint" cx="115" cy="115" r="106" fill="none" stroke="rgba(246,196,83,.55)" stroke-width="2" stroke-dasharray="3 300" stroke-linecap="round"/>
          <ellipse class="orb-gloss" cx="97" cy="101" rx="17" ry="9" fill="url(#orbHighlight)" opacity=".5" transform="rotate(-16 97 101)"/>
        </svg>"""

_BELL_SVG = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><path fill="currentColor" d="M12 22a2.4 2.4 0 0 0 2.4-2.4H9.6A2.4 2.4 0 0 0 12 22zm8-6.2-1.7-2.4v-5.2c0-3.1-1.7-5.6-4.4-6.4V6.6a1.9 1.9 0 0 0-3.8 0v1.2C7.4 3.7 5.7 6.1 5.7 9.2v5.2L4 15.8c-.4.7.1 1.5.9 1.5h14.2c.8 0 1.3-.8.9-1.5z"/></svg>'
_USER_SVG = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 21a8 8 0 0 0-16 0"/><circle cx="12" cy="8" r="4"/></svg>'


def _topbar_html(*, running: bool, mode: str) -> str:
    return f"""<header class="lt-topbar" role="banner">
  <div class="lt-topbar-left">
    <h1 class="lt-title">Live Trading</h1>
    <p class="lt-subtitle">XAUUSD · Spot Gold · M15 execution · H4 context</p>
  </div>
  <div class="lt-topbar-mid" aria-label="Account and connection status">
    <span class="chip chip-amber" title="Active account profile"><span class="chip-label">PROFILE</span><span class="chip-value">—</span></span>
    <span class="lt-chip lt-chip-demo" id="ltModeChip" title="Ledger execution mode">MODE · {_e(mode)}</span>
    <div class="chip chip-neutral" id="mt5Chip" title="MT5 price source and execution venue connection"><span class="chip-label">MT5</span><span class="chip-value" id="mt5ChipValue">—</span></div>
    <span class="lt-chip" title="Current market session (UTC time)"><span class="lt-dot" aria-hidden="true"></span><span id="ltSessionName">—</span></span>
    <span class="hdr-pill" id="hdrTradingPill">TRADING <b id="hdrTradingState">—</b></span>
    <span class="lt-updated">UPDATED <b id="headerLastUpdate">—</b></span>
  </div>
  <div class="lt-topbar-right controls">
    <label class="override-toggle auto-exec-toggle on" id="autoExecuteLabel" title="Standing authorization for guarded demo orders. ON by default; turn off to require Accept &amp; Execute. Applies when this dashboard starts the agent.">
      <input type="checkbox" id="autoExecuteToggle" checked />
      <span>AUTO EXECUTE</span>
    </label>
    <button id="startAgentBtn" class="btn btn-primary" type="button">{'Running' if running else 'Start Agent'}</button>
    <button id="stopAgentBtn" class="btn btn-danger" type="button" {'disabled' if not running else ''}>Stop Agent</button>
    <button id="installPwaBtn" class="btn btn-ghost" type="button" hidden title="Install the local dashboard as a desktop or phone app">Install App</button>
    <div class="bell-wrap" id="bellWrap">
      <button id="bellBtn" class="bell-btn" type="button" aria-label="Notifications" aria-expanded="false" aria-controls="notificationsDropdown">
        {_BELL_SVG}
        <span id="bellBadge" class="bell-badge">0</span>
      </button>
      <div id="notificationsDropdown" class="bell-dropdown" role="dialog" aria-label="Notifications" hidden>
        <div class="bell-dropdown-header"><span class="panel-title">Notifications</span><span id="bellSummary" class="muted">—</span></div>
        <ul id="notificationsList" class="notifications"></ul>
        <div class="bell-dropdown-footer muted">Proven (macro files / ledger / WGC file + ledger), never by clicking. WGC: weight 0, diagnostic, HUMAN_JUDGMENT — reconfirm the newest monthly file each month.</div>
      </div>
    </div>
    <a class="lt-icon-btn" href="/setup" title="Account &amp; Setup" aria-label="Account and setup">{_USER_SVG}</a>
  </div>
</header>
<div id="overrideBanner" class="banner banner-danger" style="display:none">DEMO OVERRIDE ACTIVE - macro/fusion gates are bypassed. This will place a bare 0.01 XAUUSD demo order if you click Accept &amp; Execute. For testing only.</div>
<div id="haltBanner" class="halt-banner" role="alert">
  <div class="halt-banner-text"><strong>Halt armed</strong> The emergency kill-switch flag is set. The agent refuses to run; no orders can be sent, even with <code>--auto-execute</code>. Only clear it when you are intentionally resuming demo trading.</div>
  <button id="resumeTradingBtn" class="halt-banner-btn" type="button">RESUME TRADING</button>
</div>"""


def _main_html() -> str:
    return """<main class="lt-main" id="mainWorkspace">
  <a class="skip-link" href="#mainWorkspace">Skip to main content</a>
  <section class="lt-overview" aria-label="Trading overview">
    <div class="lt-metric">
      <span class="lt-metric-label">Account balance</span>
      <strong class="lt-metric-value" id="heroEquity" data-account-field="balance">&mdash;</strong>
      <span class="lt-metric-sub" id="heroEquitySub">No account loaded yet.</span>
    </div>
    <div class="lt-metric" id="heroPnlCard" data-tone="neutral">
      <span class="lt-metric-label">Today's P&amp;L</span>
      <strong class="lt-metric-value" id="heroPnl">&mdash;</strong>
      <span class="lt-metric-sub" id="heroPnlSub">Drawdown &mdash; daily halt off</span>
    </div>
    <div class="lt-metric">
      <span class="lt-metric-label">Open positions</span>
      <strong class="lt-metric-value" id="heroPositions">0</strong>
      <span class="lt-metric-sub" id="heroPositionsSub">Flat &mdash; no open exposure</span>
    </div>
    <div class="lt-metric">
      <span class="lt-metric-label">Win rate <span class="lt-info" title="Closed demo trades only. Wins divided by closed trades.">?</span></span>
      <strong class="lt-metric-value" id="ltWinRate">&mdash;</strong>
      <span class="lt-metric-sub" id="ltWinRateSub">No closed demo trades yet</span>
    </div>
  </section>

  <details class="lt-card lt-rec" id="recommendationCard" aria-label="Prediction recommendation and requirements">
    <summary class="lt-rec-main-summary">
      <div class="lt-rec-main-title">
        <p class="lt-eyebrow">Advisory prediction · evidence gate</p>
        <h2 class="lt-card-title">Prediction Recommendation</h2>
      </div>
      <div class="lt-rec-main-state">
        <span class="lt-rec-call tone-warn" id="recHeadline">NOT READY</span>
        <span class="lt-chip lt-chip-neutral" id="recStatusChip">LOADING</span>
        <span class="lt-rec-chevron" aria-hidden="true">&#9662;</span>
      </div>
    </summary>
    <div class="lt-rec-body">
      <div class="lt-rec-summary" id="recSummary">Waiting for prediction evidence…</div>
      <div class="lt-rec-reasons" id="recReasons"></div>
      <details class="lt-rec-sub" id="recHorizonsDetails">
        <summary>
          <span class="lt-rec-sub-title">Horizons</span>
          <span class="lt-rec-sub-hint">Per-horizon direction, probability and sample evidence</span>
          <span class="lt-rec-chevron" aria-hidden="true">&#9662;</span>
        </summary>
        <div class="lt-rec-sub-body">
          <div class="lt-rec-table-wrap">
            <table class="lt-rec-table"><thead><tr><th>Horizon</th><th>Direction</th><th>Probabilities</th><th>Hit rate (95% CI)</th><th>Independent</th></tr></thead><tbody id="recHorizonsBody"></tbody></table>
          </div>
        </div>
      </details>
      <details class="lt-rec-sub" id="recRequirementsDetails">
        <summary>
          <span class="lt-rec-sub-title">Requirements for a recommendation</span>
          <span class="lt-rec-sub-hint">All mandatory checks must be PASS</span>
          <span class="lt-rec-chevron" aria-hidden="true">&#9662;</span>
        </summary>
        <div class="lt-rec-sub-body">
          <div class="lt-rec-table-wrap">
            <table class="lt-rec-table"><thead><tr><th>Requirement</th><th>Required</th><th>Actual</th><th>Status</th></tr></thead><tbody id="recRequirementsBody"></tbody></table>
          </div>
        </div>
      </details>
      <p class="lt-meta" id="recNote">Advisory only. This recommendation cannot originate, size, block or submit an order.</p>
    </div>
  </details>

  <section class="lt-card lt-chart" id="chartCard" aria-label="XAUUSD candlestick chart">
    <div class="lt-card-head lt-chart-head">
      <div class="lt-instrument">
        <div class="lt-instrument-badge" aria-hidden="true">XAU</div>
        <div>
          <div class="lt-instrument-title">XAUUSD <span class="lt-instrument-tag">Spot Gold</span></div>
          <div class="lt-instrument-sub">M15 execution timeframe · H4 higher-timeframe context</div>
        </div>
      </div>
      <div class="lt-price-block" aria-label="Latest price">
        <strong id="ltPrice">&mdash;</strong>
        <span id="ltPriceChange" class="lt-price-change">&mdash;</span>
      </div>
    </div>
    <div class="lt-chart-toolbar">
      <div class="lt-tf-group" role="group" aria-label="Chart timeframe">
        <button class="lt-tf active" type="button" aria-pressed="true" title="M15 is the execution timeframe">M15</button>
        <button class="lt-tf" type="button" disabled title="H4 is collected for context only and is not charted">H4</button>
        <button class="lt-tf" type="button" disabled title="H1 is not collected in v1">H1</button>
        <button class="lt-tf" type="button" disabled title="D1 is not collected in v1">D1</button>
      </div>
      <div class="lt-chart-badges" id="chartBadges"><span class="badge badge-neutral">WAITING FOR BARS</span></div>
      <span class="chart-refresh-note" id="chartRefreshNote" role="status"></span>
      <button class="btn btn-ghost btn-small" id="refreshChartBtn" type="button" title="Re-read the ledger and redraw the candlesticks">Refresh</button>
    </div>
    <div class="lt-chart-wrap"><canvas id="priceChart" aria-label="Price chart" height="360"></canvas></div>
    <div class="lt-chart-foot"><span id="chartFooterText">Bars will appear when the bot writes them to the ledger.</span><span id="chartTimeRange" class="muted"></span></div>
  </section>

  <section class="lt-card lt-opp" id="opportunityCard" aria-label="Trading opportunity">
    <div class="lt-card-head lt-opp-head">
      <div>
        <p class="lt-eyebrow">Trading opportunity</p>
        <h2 class="lt-card-title">XAUUSD · <span id="ltOppDirection">Awaiting evaluation</span></h2>
        <p class="lt-card-sub" id="ltOppDirectionSub">The deterministic engine evaluates conditions each cycle.</p>
      </div>
      <div class="lt-opp-score">
        <span class="lt-opp-score-label">Combined score</span>
        <strong class="signal-score" id="signalScore">&mdash;</strong>
        <div class="signal-bar"><span id="signalBar" style="width:0%"></span></div>
        <span class="lt-opp-threshold">Entry gate: &ge; +0.200 and no blockers</span>
      </div>
    </div>
    <div class="opportunity-body">
      <dl class="opportunity-meta">
        <div><dt>Fundamentals score <span class="lt-info" title="Gold macro backdrop - what to consider.">?</span></dt><dd id="oppFundScore">&mdash;</dd></div>
        <div><dt>Technicals score <span class="lt-info" title="M15 price structure - when to act.">?</span></dt><dd id="oppTechScore">&mdash;</dd></div>
        <div><dt>Overseer</dt><dd id="oppOverseerVerdict">&mdash;</dd></div>
        <div><dt>Gate</dt><dd id="oppGate">&mdash;</dd></div>
      </dl>
      <div class="lt-opp-status-grid">
        <div class="lt-status-cell"><span>Execution permission</span><strong id="oppPermission">&mdash;</strong></div>
        <div class="lt-status-cell"><span>Prediction context</span><strong id="oppPrediction">&mdash;</strong></div>
        <div class="lt-status-cell"><span>Risk assessment</span><strong id="oppRisk">&mdash;</strong></div>
      </div>
      <p class="lt-opp-reason" id="opportunityReason">&mdash;</p>
      <div class="opportunity-actions">
        <button class="btn btn-ghost" id="reviewEvidenceBtn" type="button">Review Evidence</button>
        <button class="btn btn-secondary" id="declineBtn" type="button">Decline</button>
        <button class="btn btn-execute" id="acceptBtn" type="button" disabled><svg class="lock-icon" id="acceptLock" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path fill="currentColor" d="M17 8V7a5 5 0 0 0-10 0v1H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10a2 2 0 0 0-2-2h-1zm-9-1a3 3 0 0 1 6 0v1H8V7z"/></svg>Accept &amp; Execute</button>
      </div>
      <p class="hint">Accept &amp; Execute stays locked until every preflight item is PASS and the decision is ENTER_LONG. A high opportunity score never implies guaranteed profit and never overrides risk controls.</p>
    </div>
  </section>

  <section class="lt-card lt-trades" id="liveTradesCard" aria-label="Active positions">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Positions</p>
        <h2 class="lt-card-title">Active Positions</h2>
        <p class="lt-card-sub">Open demo exposure with floating P/L, protective levels and a guarded End Trade action.</p>
      </div>
      <span id="liveTradesCount" class="badge badge-neutral">0 open</span>
    </div>
    <div id="liveTradesList" class="live-trades"></div>
  </section>

  <section class="lt-card lt-records" id="evidenceGrid" aria-label="Trading records and evidence">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Records &amp; evidence</p>
        <h2 class="lt-card-title">Trading Records</h2>
        <p class="lt-card-sub">Every decision is reproducible from persisted inputs and versions.</p>
      </div>
      <div class="lt-tabs" role="tablist" aria-label="Record views">
        <button class="lt-tab active" type="button" role="tab" aria-selected="true" data-lt-tab="decisions">Latest decisions</button>
        <button class="lt-tab" type="button" role="tab" aria-selected="false" data-lt-tab="orders">Recent orders</button>
        <button class="lt-tab" type="button" role="tab" aria-selected="false" data-lt-tab="positions">Positions &amp; traces</button>
        <button class="lt-tab" type="button" role="tab" aria-selected="false" data-lt-tab="equity">Equity</button>
      </div>
    </div>
    <div class="lt-tab-pane active" data-lt-pane="decisions">
      <div class="evidence-item"><dt>Latest decisions</dt><dd id="latestDecisions" class="muted">&mdash;</dd></div>
    </div>
    <div class="lt-tab-pane" data-lt-pane="orders" hidden>
      <div class="evidence-item"><dt>Recent orders</dt><dd id="recentOrders" class="muted">&mdash;</dd></div>
    </div>
    <div class="lt-tab-pane" data-lt-pane="positions" hidden>
      <div class="evidence-item"><dt>Positions</dt><dd id="recentPositions" class="muted">&mdash;</dd></div>
      <div class="evidence-item evidence-aggregate">
        <dt>Positions &middot; aggregate <span class="agg-note" id="aggNote">all ledger rows</span><button class="trace-dl" id="downloadAllTracesBtn" type="button" title="Download every position plus its ledger trace as JSON">Download all</button></dt>
        <dd id="positionAggregate" class="muted">&mdash;</dd>
      </div>
    </div>
    <div class="lt-tab-pane" data-lt-pane="equity" hidden>
      <div class="evidence-item"><dt>Equity curve</dt><dd id="equitySummary" class="muted">&mdash;</dd></div>
    </div>
  </section>

  <section class="lt-card lt-activity" id="systemActivitySection" aria-label="System activity">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">System activity</p>
        <h2 class="lt-card-title">Agents &amp; Engines</h2>
        <p class="lt-card-sub">A simplified view of what each stage of the deterministic pipeline is doing. Statuses come from persisted ledger state.</p>
      </div>
    </div>
    <div class="lt-agent-grid">
      <div class="node" id="mt5"><span class="lt-agent-name">Market data agent</span><div class="kv"><span>Feed</span><span id="kvMt5">&mdash;</span></div><span class="lt-agent-desc">MT5 XAUUSD price source and execution venue.</span></div>
      <div class="node" id="fundamental"><span class="lt-agent-name">Fundamental analysis</span><div class="kv"><span>Score</span><span id="kvFundScore">&mdash;</span></div><div class="kv"><span>Macro</span><span id="kvFundStale">&mdash;</span></div><span class="lt-agent-desc">Gold macro backdrop — what to consider.</span></div>
      <div class="node" id="technical"><span class="lt-agent-name">Technical analysis</span><div class="kv"><span>Score</span><span id="kvTechScore">&mdash;</span></div><div class="kv"><span>ATR</span><span id="kvTechAtr">&mdash;</span></div><span class="lt-agent-desc">M15 price structure — when to act.</span></div>
      <div class="node" id="prediction"><span class="lt-agent-name">Prediction agent</span><div class="kv"><span>State</span><span id="kvPredictionStatus">&mdash;</span></div><div class="kv"><span>Calibration</span><span id="kvPredictionCal">&mdash;</span></div><span class="lt-agent-desc">Advisory forecast context; never an execution trigger.</span></div>
      <div class="node" id="overseer"><span class="lt-agent-name">Overseer</span><div class="kv"><span>Verdict</span><span id="kvOverseerVerdict">&mdash;</span></div><div class="kv"><span>Blocker</span><span id="kvGateBlocker">&mdash;</span></div><span class="lt-agent-desc">Rule-based referee — arbitrates, never originates trades.</span></div>
      <div class="node" id="execution"><span class="lt-agent-name">Execution engine</span><div class="kv"><span>Authority</span><span>deterministic</span></div><div class="kv"><span>Mode</span><span>DEMO ONLY</span></div><span class="lt-agent-desc">Owns sizing, stops, targets and all execution.</span></div>
    </div>
  </section>

  <details class="lt-card lt-diagnostics" id="terminalSection" aria-label="Agent Terminal">
    <summary>
      <span><span class="lt-eyebrow">Diagnostics</span><span class="lt-diag-title">Agent terminal &amp; runtime logs</span></span>
      <span id="terminalStatus" class="badge badge-neutral">__TERMINAL_STATUS__</span>
    </summary>
    <div class="lt-diag-body">
      <pre id="terminal" tabindex="0" aria-label="Agent output"></pre>
      <div class="terminal-footer"><button class="btn btn-ghost" id="copyLogsBtn" type="button">Copy logs</button><span class="muted" id="logCount">0 lines</span></div>
    </div>
  </details>
</main>"""


def _rail_html() -> str:
    return f"""<aside class="lt-rail" aria-label="Intelligence and monitoring">
  <section class="lt-rail-card manager-card" id="managerCard" aria-label="AI decision manager">
    <div class="orb-toast" id="orbToast" role="status" aria-live="polite"></div>
    <div class="lt-rail-head">
      <div>
        <p class="lt-eyebrow">Fusion &amp; overseer</p>
        <h2 class="lt-card-title">AI Decision Manager</h2>
      </div>
    </div>
    <div class="lt-manager-result" role="status" aria-live="polite">
      <span class="manager-label">MANAGER</span>
      <span class="manager-decision" id="managerDecision">&mdash;</span>
      <span class="manager-status" id="managerStatus">IDLE</span>
    </div>
    <div class="lt-orb-center">
      <div class="manager-orb-wrap" id="managerOrbWrap" role="img" aria-label="current manager decision">
        <div class="orb-aura" aria-hidden="true"></div>
        {_ORB_SVG}
      </div>
    </div>
    <p class="lt-rail-sub">How the deterministic engine reached the current call. Expand the details for advisory AI and prediction context.</p>
    <div class="anatomy" id="anatomyPanel">
      <div class="anatomy-title-row">
        <h3 class="anatomy-title">Decision anatomy</h3>
        <span class="anatomy-stamp" id="anatomyStamp"></span>
      </div>
      <p class="anatomy-legend" id="anatomyLegend">Combined score = 0.60 × fundamentals + 0.40 × technicals · entry gate ≥ +0.200 with no blockers</p>
      <div class="lt-dm-list">
        <div class="lt-dm-row">
          <div class="lt-dm-head"><span class="lt-dm-name">Fundamentals</span><span class="anat-word" id="anFundWord">&mdash;</span></div>
          <div class="anatomy-track"><span class="anatomy-fill" id="anFundBar"></span></div>
          <div class="lt-dm-foot"><span class="anat-cap" id="anFundDetail">Fundamental score × weight → contribution</span><span class="anat-num" id="anFund">&mdash;</span></div>
        </div>
        <div class="lt-dm-row">
          <div class="lt-dm-head"><span class="lt-dm-name">Technicals</span><span class="anat-word" id="anTechWord">&mdash;</span></div>
          <div class="anatomy-track"><span class="anatomy-fill" id="anTechBar"></span></div>
          <div class="lt-dm-foot"><span class="anat-cap" id="anTechDetail">Technical score × weight → contribution</span><span class="anat-num" id="anTech">&mdash;</span></div>
        </div>
        <div class="lt-dm-row">
          <div class="lt-dm-head"><span class="lt-dm-name">Overseer &amp; fusion call</span><span class="anat-word" id="anCallWord">&mdash;</span></div>
          <div class="anatomy-track anatomy-track-center"><span class="anatomy-center-fill" id="anCombinedFill"></span></div>
          <div class="lt-dm-foot"><span class="anat-cap" id="anCallSub">overseer — · needs ≥ +0.200</span><span class="anat-num" id="anCombined">&mdash;</span></div>
        </div>
        <div class="anatomy-line anatomy-blocker" id="anBlockerWrap">
          <span class="anatomy-label">Blocked by</span>
          <span class="anatomy-track anatomy-track-empty"></span>
          <span class="anatomy-value" id="anBlocker">&mdash;</span>
        </div>
      </div>
      <details class="lt-details">
        <summary>Advisory context: AI &amp; prediction</summary>
        <div class="anatomy-context-grid">
          <div class="anatomy-context-card"><div class="anatomy-context-label">AI advisory context</div><div class="anatomy-context-value" id="anAiWord">&mdash;</div><div class="anatomy-context-detail" id="anAiDetail">No AI assessment loaded.</div></div>
          <div class="anatomy-context-card"><div class="anatomy-context-label">Prediction context</div><div class="anatomy-context-value" id="anPredWord">&mdash;</div><div class="anatomy-context-detail" id="anPredDetail">No prediction loaded.</div></div>
        </div>
      </details>
      <details class="lt-details">
        <summary>Prediction details (advisory)</summary>
        <div class="lt-ai-head"><span class="intel-chip tone-neutral" id="predStatus">PENDING</span></div>
        <ul class="intel-list" id="predRows"><li class="intel-row"><span class="intel-key">horizons</span><span class="intel-val">PENDING</span></li></ul>
        <p class="lt-meta" id="predCalibration">PENDING — calibration state not loaded.</p>
        <p class="lt-meta" id="predNote">Probabilities are baseline model output, never a guarantee. Insufficient samples stay labelled INSUFFICIENT_DATA.</p>
      </details>
    </div>
  </section>

  <section class="lt-rail-card" id="sentimentCard" aria-label="Market sentiment">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Market Sentiment</h2>
      <span class="intel-chip tone-neutral" id="intelFreshnessChip">PENDING</span>
    </div>
    <div class="lt-sentiment">
      <div>
        <span class="lt-eyebrow">Direction</span>
        <strong class="lt-sentiment-label neutral" id="ltSentimentLabel">Neutral</strong>
        <span class="lt-sentiment-note" id="ltSentimentNote">Waiting for the latest evaluation.</span>
      </div>
      <div class="lt-sentiment-gauge" aria-hidden="true">
        <span class="lt-gauge-track"><span id="ltSentimentMeter" class="lt-gauge-fill neutral"></span></span>
        <span class="lt-gauge-axis"><i>Bearish</i><i>Neutral</i><i>Bullish</i></span>
      </div>
    </div>
    <div class="lt-kv-row"><span>H4 context trend</span><span class="eq-value" id="eqH4Regime">&mdash;</span></div>
    <div class="lt-ai-summary">
      <div class="lt-ai-head"><span class="lt-eyebrow">AI advisory</span><span class="intel-chip tone-neutral" id="intelStatus">PENDING</span></div>
      <p class="lt-ai-summary-text" id="intelSummary">PENDING — waiting for the first refresh.</p>
      <ul class="intel-list" id="intelFactors"></ul>
      <p class="lt-meta" id="intelMeta">No assessment loaded; nothing is assumed. AI is advisory only and can never execute.</p>
    </div>
  </section>

  <section class="lt-rail-card" id="executionStatusCard" aria-label="Execution status">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Execution Status</h2>
      <span class="lt-chip lt-chip-demo">DEMO ONLY</span>
    </div>
    <div class="lt-exec-status">
      <div class="lt-exec-headline neutral" id="ltExecutionHeadline">Checking readiness…</div>
      <p class="lt-exec-detail" id="ltExecutionDetail">A running engine is not the same as an authorised trade.</p>
    </div>
    <div class="lt-chip-row">
      <div class="chip chip-neutral" id="botChip"><span class="chip-label">BOT</span><span class="chip-value" id="botChipValue">&mdash;</span></div>
      <div class="chip chip-neutral" id="riskChip"><span class="chip-label">RISK</span><span class="chip-value" id="riskChipValue">&mdash;</span></div>
    </div>
    <div class="upstream-line" id="upstreamLine"><span class="up-dot idle" id="upstreamDot"></span><span class="up-text" id="upstreamText">upstream: waiting</span><span class="up-count" id="upstreamCount">0 frames</span></div>
    <div class="cycle-progress" id="cycleProgress" aria-live="polite"><span class="cycle-label">CYCLE</span><span class="cycle-text" id="cycleProgressText">waiting for state</span></div>
    <dl class="lt-kv">
      <div><dt>Kill switch / halt</dt><dd class="eq-value" id="eqHalt">&mdash;</dd></div>
      <div><dt>News blackout</dt><dd class="eq-value" id="eqBlackout">&mdash;</dd></div>
      <div><dt>Spread check</dt><dd class="eq-value" id="eqSpread">&mdash;</dd></div>
      <div><dt>MT5 connection</dt><dd class="eq-value" id="eqMt5">&mdash;</dd></div>
      <div><dt>Last evaluation</dt><dd class="eq-value" id="eqLastDecision">&mdash;</dd></div>
      <div><dt>Next scheduled event</dt><dd class="eq-value" id="eqNextEvent">&mdash;</dd></div>
    </dl>
  </section>

  <section class="lt-rail-card" id="strategiesCard" aria-label="Active strategies">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Active Strategies</h2>
      <span class="intel-chip tone-neutral" id="policyStatus">PENDING</span>
    </div>
    <div class="lt-strategy">
      <div class="lt-strategy-name">Deterministic gold strategy</div>
      <p class="lt-strategy-meta" id="policyActive">PENDING — active policy not loaded.</p>
      <p class="lt-strategy-note" id="policyShadow">Shadow candidates: PENDING</p>
      <div class="lt-strategy-tags"><span class="lt-tag">Risk: deterministic engine</span><span class="lt-tag">XAUUSD · M15 · H4 context</span></div>
      <div class="lt-strategy-actions"><a class="lt-link-btn" href="/policies">Configure on Adaptive Policies →</a></div>
    </div>
    <p class="lt-meta">Advisory parameters only. Promotion requires shadow evidence and explicit human approval; AI actors are refused.</p>
  </section>
</aside>"""


def build_live_trading_body(
    *,
    sidebar_html: str,
    banners_html: str,
    dialogs_html: str,
    footer_html: str,
    running: bool,
    mode: str,
    profile: str,
) -> str:
    topbar = _topbar_html(running=running, mode=mode)
    main = _main_html().replace("__TERMINAL_STATUS__", "STREAMING" if running else "IDLE")
    shell = '<div class="lt-shell">' + _rail_html() + "\n" + main + "</div>"
    return "".join(
        [
            sidebar_html,
            banners_html,
            "\n",
            topbar,
            "\n",
            shell,
            "\n",
            dialogs_html,
            "\n",
            footer_html,
            "\n",
        ]
    )

# ============================================================================
# Dashboard (/) — premium overview page
# ============================================================================

DASH_CSS = r"""
.lt-page .home-flow.overview-flow{grid-area:main;width:auto !important;max-width:none !important;margin:0 !important;padding:0 !important;display:flex;flex-direction:column;gap:16px;min-width:0}
.lt-page .lt-dash-account .top-panel-row{width:100% !important;margin:0 !important;grid-template-columns:repeat(2,minmax(0,1fr)) !important;gap:12px !important}
.lt-page .lt-dash-account .panel{margin:0 !important;padding:14px 16px !important;border-radius:12px !important}
.lt-workspace-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px;margin-top:14px}
.lt-workspace-card{display:flex;gap:12px;align-items:flex-start;padding:14px;border:1px solid var(--lt-border);border-radius:12px;background:var(--lt-surface);text-decoration:none;color:var(--lt-text);transition:border-color .16s ease,transform .16s ease}
.lt-workspace-card:hover,.lt-workspace-card:focus-visible{border-color:color-mix(in srgb, var(--lt-accent) calc(.5 * 100%), transparent);transform:translateY(-1px);outline:none}
.lt-workspace-ico{flex:0 0 34px;width:34px;height:34px;border-radius:9px;border:1px solid color-mix(in srgb, var(--lt-accent) calc(.32 * 100%), transparent);background:color-mix(in srgb, var(--lt-accent) calc(.12 * 100%), transparent);color:var(--lt-accent2);display:flex;align-items:center;justify-content:center}
.lt-workspace-card strong{display:block;font-size:12.5px;font-weight:700;color:var(--lt-text);margin-bottom:3px}
.lt-workspace-card span{display:block;font-size:10.5px;line-height:1.5;color:var(--lt-muted)}
.lt-dash-ai{display:flex;flex-direction:column;gap:4px;margin-top:12px}
.lt-dash-ai strong{font-size:20px;font-weight:700;color:var(--lt-text);letter-spacing:-.01em}
.lt-dash-ai p{margin:0;font-size:10.5px;line-height:1.45;color:var(--lt-muted)}
.lt-status-list{margin:12px 0 0;padding:0;display:flex;flex-direction:column;border-top:1px solid var(--lt-border)}
.lt-status-list>div{display:flex;justify-content:space-between;gap:10px;align-items:baseline;padding:8px 0;border-bottom:1px solid rgba(37,45,66,.6);font-size:10.5px}
.lt-status-list>div:last-child{border-bottom:none}
.lt-status-list dt{color:var(--lt-muted)}
.lt-status-list dd{margin:0;text-align:right;color:var(--lt-text);font-weight:600;overflow-wrap:anywhere}
.lt-quick-links{display:flex;flex-direction:column;gap:8px;margin-top:12px}
.lt-quick-links a{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:9px 11px;border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-surface);color:var(--lt-text);text-decoration:none;font-size:11px;font-weight:600}
.lt-quick-links a:hover{border-color:color-mix(in srgb, var(--lt-accent) calc(.5 * 100%), transparent);color:#fff}
@media (max-width:900px){
  .lt-page .lt-dash-account .top-panel-row{grid-template-columns:1fr !important}
}"""

_DASH_ICONS = {
    "live": '<path d="M3 3v18h18"/><path d="m7 14 4-4 3 3 5-6"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 7v5l3 2"/>',
    "market": '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    "setup": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    "strategies": '<path d="M4 6h16"/><path d="M4 12h16"/><path d="M4 18h10"/><circle cx="18" cy="18" r="2"/>',
    "diagnostics": '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3h.1a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9v.1a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
}


def _dash_icon(key: str) -> str:
    return ('<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            + _DASH_ICONS[key] + '</svg>')


def _dashboard_topbar_html(*, running: bool, mode: str) -> str:
    return f"""<header class="lt-topbar" id="overview" role="banner">
  <div class="lt-topbar-left">
    <h1 class="lt-title">Dashboard</h1>
    <p class="lt-subtitle">Quantment Gold Bot · AI-Enhanced Quant Intelligence · XAUUSD · DEMO ONLY</p>
  </div>
  <div class="header-center" aria-label="Service status">
    <span class="chip chip-amber" title="Active account profile"><span class="chip-label">PROFILE</span><span class="chip-value">—</span></span>
    <span class="lt-chip lt-chip-demo" title="Ledger execution mode">MODE · {_e(mode)}</span>
    <div class="chip chip-neutral" id="mt5Chip" title="MT5 connection"><span class="chip-label">MT5</span><span class="chip-value" id="mt5ChipValue">—</span></div>
    <span class="hdr-pill" id="hdrTradingPill">TRADING <b id="hdrTradingState">—</b></span>
    <span class="hdr-pill" id="hdrIntelligencePill">INTELLIGENCE <b id="hdrIntelligenceState">PENDING</b></span>
    <span class="hdr-pill" id="hdrResearchPill">RESEARCH <b id="hdrResearchState">PENDING</b></span>
    <span class="lt-updated">UPDATED <b id="headerLastUpdate">—</b></span>
  </div>
  <div class="lt-topbar-right controls">
    <label class="override-toggle auto-exec-toggle on" id="autoExecuteLabel" title="Standing authorization for guarded demo orders. ON by default; turn off to require Accept &amp; Execute. Applies when this dashboard starts the agent.">
      <input type="checkbox" id="autoExecuteToggle" checked />
      <span>AUTO EXECUTE</span>
    </label>
    <button id="startAgentBtn" class="btn btn-primary" type="button">{'Running' if running else 'Start Agent'}</button>
    <button id="stopAgentBtn" class="btn btn-danger" type="button" {'disabled' if not running else ''}>Stop Agent</button>
    <button id="installPwaBtn" class="btn btn-ghost" type="button" hidden title="Install the local dashboard as a desktop or phone app">Install App</button>
    <div class="bell-wrap" id="bellWrap">
      <button id="bellBtn" class="bell-btn" type="button" aria-label="Notifications" aria-expanded="false" aria-controls="notificationsDropdown">
        {_BELL_SVG}
        <span id="bellBadge" class="bell-badge">0</span>
      </button>
      <div id="notificationsDropdown" class="bell-dropdown" role="dialog" aria-label="Notifications" hidden>
        <div class="bell-dropdown-header"><span class="panel-title">Notifications</span><span id="bellSummary" class="muted">—</span></div>
        <ul id="notificationsList" class="notifications"></ul>
        <div class="bell-dropdown-footer muted">Proven (macro files / ledger / WGC file + ledger), never by clicking. WGC: weight 0, diagnostic, HUMAN_JUDGMENT — reconfirm the newest monthly file each month.</div>
      </div>
    </div>
    <a class="lt-icon-btn" href="/setup" title="Account &amp; Setup" aria-label="Account and setup">{_USER_SVG}</a>
  </div>
</header>
<div id="overrideBanner" class="banner banner-danger" style="display:none">DEMO OVERRIDE ACTIVE - macro/fusion gates are bypassed. This will place a bare 0.01 XAUUSD demo order if you click Accept &amp; Execute. For testing only.</div>
<div id="haltBanner" class="halt-banner" role="alert">
  <div class="halt-banner-text"><strong>Halt armed</strong> The emergency kill-switch flag is set. The agent refuses to run; no orders can be sent, even with <code>--auto-execute</code>. Only clear it when you are intentionally resuming demo trading.</div>
  <button id="resumeTradingBtn" class="halt-banner-btn" type="button">RESUME TRADING</button>
</div>"""


def _dashboard_main_html(profile_mission_html: str) -> str:
    cards = [
        ("live", "/live-trading", "Live Trading", "Chart, decision manager, opportunity actions, open positions and the agent terminal."),
        ("history", "/performance", "Trade History", "Closed trades, equity curve, ledger counts and honest analytics gaps."),
        ("market", "/intelligence", "Market Analysis", "Advisory AI summary, market structure and data provenance. AI cannot execute."),
        ("setup", "/setup", "Setup & Preflight", "Account profile, mission gates, demo login and the agent preflight checklist."),
        ("strategies", "/policies", "Strategies", "Adaptive policy registry with shadow candidates and human-gated promotion."),
        ("diagnostics", "/operations", "Diagnostics", "Agent architecture, execution vitals, data coverage and service health."),
    ]
    cards_html = "".join(
        f'<a class="lt-workspace-card" href="{href}"><span class="lt-workspace-ico">{_dash_icon(icon)}</span>'
        f'<span><strong>{_e(title)}</strong><span>{_e(desc)}</span></span></a>'
        for icon, href, title, desc in cards
    )
    return f"""<main class="home-flow overview-flow" id="mainWorkspace">
  <a class="skip-link" href="#mainWorkspace">Skip to main content</a>
  <section class="lt-overview" aria-label="Desk summary">
    <div class="lt-metric">
      <span class="lt-metric-label">Account balance</span>
      <strong class="lt-metric-value" id="heroEquity" data-account-field="balance">&mdash;</strong>
      <span class="lt-metric-sub" id="heroEquitySub">No account loaded yet.</span>
    </div>
    <div class="lt-metric" id="heroPnlCard" data-tone="neutral">
      <span class="lt-metric-label">Today's P&amp;L</span>
      <strong class="lt-metric-value" id="heroPnl">&mdash;</strong>
      <span class="lt-metric-sub" id="heroPnlSub">Drawdown &mdash; daily halt off</span>
    </div>
    <div class="lt-metric">
      <span class="lt-metric-label">Open positions</span>
      <strong class="lt-metric-value" id="heroPositions">0</strong>
      <span class="lt-metric-sub" id="heroPositionsSub">Flat &mdash; no open exposure</span>
    </div>
    <div class="lt-metric" id="heroDecisionCard" data-tone="neutral">
      <span class="lt-metric-label">Latest decision</span>
      <strong class="lt-metric-value" id="heroDecision">&mdash;</strong>
      <span class="lt-metric-sub" id="heroDecisionSub">No decision loaded yet.</span>
    </div>
  </section>

  <section class="lt-card" aria-label="Desk workspaces">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Workspace</p>
        <h2 class="lt-card-title">Jump into the desk</h2>
        <p class="lt-card-sub">Each surface answers one question. This Dashboard is the glance; trading, records and reference live on their own pages.</p>
      </div>
    </div>
    <div class="lt-workspace-grid">{cards_html}</div>
  </section>

  <section class="lt-card lt-dash-account" aria-label="Account profile and mission">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Configuration</p>
        <h2 class="lt-card-title">Account Profile &amp; Mission</h2>
        <p class="lt-card-sub">Risk profile and demo-to-live promotion gates. Expand either row for the full specification.</p>
      </div>
    </div>
    {profile_mission_html}
  </section>
</main>"""


def _dashboard_rail_html() -> str:
    return f"""<aside class="lt-rail" aria-label="Desk status">
  <section class="lt-rail-card" id="heroAICard" aria-label="AI advisory" data-tone="neutral">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">AI Advisory</h2>
      <span class="intel-chip tone-neutral" id="intelStatus">PENDING</span>
    </div>
    <div class="lt-dash-ai">
      <strong id="heroAI">&mdash;</strong>
      <p id="heroAIMeta">Advisory only &mdash; cannot execute</p>
    </div>
    <div class="lt-ai-summary">
      <p class="lt-ai-summary-text" id="intelSummary">PENDING — waiting for the first refresh.</p>
      <ul class="intel-list" id="intelFactors"></ul>
      <p class="lt-meta" id="intelMeta">No assessment loaded; nothing is assumed. AI is advisory only and can never execute.</p>
    </div>
  </section>

  <section class="lt-rail-card" aria-label="Desk status">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Desk Status</h2>
      <span class="lt-chip lt-chip-demo">DEMO ONLY</span>
    </div>
    <dl class="lt-status-list">
      <div><dt>Agent</dt><dd><span class="chip chip-neutral" id="botChip"><span class="chip-label">BOT</span><span class="chip-value" id="botChipValue">&mdash;</span></span></dd></div>
      <div><dt>Session</dt><dd id="heroSession">&mdash;</dd></div>
      <div><dt>Risk</dt><dd><span class="chip chip-neutral" id="riskChip"><span class="chip-label">RISK</span><span class="chip-value" id="riskChipValue">&mdash;</span></span></dd></div>
      <div><dt>Engine</dt><dd id="heroSessionSub">Agent stopped &mdash; loopback &mdash; DEMO ONLY</dd></div>
    </dl>
  </section>

  <section class="lt-rail-card" aria-label="Quick links">
    <div class="lt-rail-head"><h2 class="lt-card-title">Operator Controls</h2></div>
    <div class="lt-quick-links">
      <a href="/settings"><span>Server, kill switch &amp; demo override</span><span>&rarr;</span></a>
      <a href="/setup"><span>Account &amp; preflight</span><span>&rarr;</span></a>
      <a href="/feedback"><span>Support &amp; feedback</span><span>&rarr;</span></a>
    </div>
    <p class="lt-meta">Restart, shutdown and the emergency kill switch live in Settings. Risk exits remain veto-immune.</p>
  </section>
</aside>"""


def build_dashboard_body(
    *,
    sidebar_html: str,
    banners_html: str,
    profile_mission_html: str,
    dialogs_html: str,
    footer_html: str,
    running: bool,
    mode: str,
) -> str:
    topbar = _dashboard_topbar_html(running=running, mode=mode)
    shell = '<div class="lt-shell">' + _dashboard_main_html(profile_mission_html) + "\n" + _dashboard_rail_html() + "</div>"
    return "".join([sidebar_html, banners_html, "\n", topbar, "\n", shell, "\n", dialogs_html, "\n", footer_html, "\n"])


# ============================================================================
# Trade History (/performance) — premium performance page
# ============================================================================

TRADE_HISTORY_CSS = r"""
.lt-th-shell .lt-overview{grid-template-columns:repeat(4,minmax(0,1fr))}
.lt-th-head{align-items:center}
.lt-th-head-right{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-left:auto}
.lt-th-curve{width:100%;height:190px;display:block;margin-top:12px;background:var(--lt-inset);border:1px solid var(--lt-border);border-radius:10px}
.lt-th-table-wrap{margin-top:12px;border:1px solid var(--lt-border);border-radius:10px;overflow:auto;background:var(--lt-inset)}
.lt-th-table{width:100%;border-collapse:collapse;font-size:11.5px;font-variant-numeric:tabular-nums}
.lt-th-table th{position:sticky;top:0;background:#131a2c;color:var(--lt-muted);font-size:9.5px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;text-align:left;padding:9px 10px;border-bottom:1px solid var(--lt-border);white-space:nowrap}
.lt-th-table td{padding:9px 10px;border-bottom:1px solid rgba(37,45,66,.6);color:var(--lt-text);white-space:nowrap}
.lt-th-table tr:last-child td{border-bottom:none}
.lt-th-table tbody tr:hover{background:color-mix(in srgb, var(--lt-accent) calc(.06 * 100%), transparent)}
.lt-th-table .num{text-align:right}
.lt-th-table .pos{color:var(--lt-pos);font-weight:700}
.lt-th-table .neg{color:var(--lt-neg);font-weight:700}
.lt-th-table .muted{color:var(--lt-muted)}
.lt-th-empty{padding:22px;text-align:center;color:var(--lt-muted);font-size:12px}
.lt-th-tabs{display:inline-flex;gap:2px;padding:3px;background:var(--lt-surface);border:1px solid var(--lt-border);border-radius:9px}
.lt-th-tabs .lt-tab.active{background:color-mix(in srgb, var(--lt-accent) calc(.18 * 100%), transparent);color:var(--lt-accent2)}
.lt-count-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:12px}
.lt-count-tile{border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-surface);padding:10px 11px;display:flex;flex-direction:column;gap:3px}
.lt-count-tile span{font-size:9px;text-transform:uppercase;letter-spacing:.08em;color:var(--lt-muted);font-weight:700}
.lt-count-tile strong{font-size:15px;font-weight:700;color:var(--lt-text);font-variant-numeric:tabular-nums}
.lt-quick-links{display:flex;flex-direction:column;gap:8px;margin-top:12px}
.lt-quick-links a{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:9px 11px;border:1px solid var(--lt-border);border-radius:9px;background:var(--lt-surface);color:var(--lt-text);text-decoration:none;font-size:11px;font-weight:600}
.lt-quick-links a:hover{border-color:color-mix(in srgb, var(--lt-accent) calc(.5 * 100%), transparent);color:#fff}
@media (max-width:1320px){.lt-th-shell .lt-overview{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:640px){
  .lt-th-shell .lt-overview{grid-template-columns:1fr 1fr}
  .lt-th-head-right{margin-left:0}
  .lt-th-curve{height:150px}
}"""

TRADE_HISTORY_JS = r"""
(function () {
  function text(id, value) {
    var el = document.getElementById(id);
    if (el) { el.textContent = value == null ? '\u2014' : String(value); }
  }
  function tone(id, on) {
    var el = document.getElementById(id);
    if (el) { el.className = 'intel-chip ' + (on ? 'tone-green' : 'tone-neutral'); }
  }
  function money(v) {
    if (v == null || isNaN(Number(v))) { return '\u2014'; }
    return Number(v).toFixed(2);
  }
  function shortTime(v) {
    if (!v) { return '\u2014'; }
    try {
      return localTimeText(v, {year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false});
    } catch (e) { return String(v); }
  }
  wsLoadVersion();
  wsFetch('/api/state').then(function (payload) {
    var s = payload.state || payload;
    tone('wsPerfStatus', true);
    text('wsPerfStatus', String(s.mode || 'unknown').replace(/_/g, ' ').toUpperCase());
    var eq = s.equity != null ? s.equity : s.initial_equity;
    text('wsEquity', eq == null ? '\u2014' : money(eq));
    text('wsEquityMeta', 'initial: ' + money(s.initial_equity) + ' \u00b7 final: ' + money(s.final_equity));
    text('wsPnl', s.daily_pnl == null ? '\u2014' : ((Number(s.daily_pnl) >= 0 ? '+' : '') + money(s.daily_pnl)));
    text('wsPnlMeta', 'daily halt: ' + (s.daily_halt ? 'ON' : 'off'));
    var dd = s.risk_state && s.risk_state.current_drawdown_pct;
    text('wsDrawdown', dd == null ? '\u2014' : Number(dd).toFixed(2) + '%');
    text('wsDrawdownMeta', 'kill switch: ' + ((s.risk_state && s.risk_state.kill_switch) ? 'ENGAGED' : 'off') + ' \u00b7 max DD halt: ' + (s.max_drawdown_halt ? 'ON' : 'off'));
    var acct = (s.exec_quality && s.exec_quality.account_summary) || null;
    var closed = acct && acct.closed_trades != null ? Number(acct.closed_trades) : null;
    var wins = acct && acct.wins != null ? Number(acct.wins) : null;
    if (closed && wins != null) {
      text('wsWinRate', ((wins / closed) * 100).toFixed(1) + '%');
      text('wsWinRateSub', wins + ' wins / ' + closed + ' closed demo trades');
    } else {
      text('wsWinRate', '\u2014');
      text('wsWinRateSub', 'No closed demo trades yet');
    }

    // equity curve (real points from the ledger state)
    var curve = s.equity_curve || [];
    var svg = document.getElementById('wsEquityCurve');
    var curveMeta = document.getElementById('wsEquityCurveMeta');
    if (svg) {
      var pts = curve.filter(function (p) { return p && p.equity != null && !isNaN(Number(p.equity)); });
      if (pts.length < 2) {
        svg.innerHTML = '<text x="20" y="100" fill="var(--lt-muted)" font-size="12" font-family="Inter,system-ui,sans-serif">Not enough equity points yet.</text>';
        text('wsEquityCurveMeta', 'Equity curve points: ' + pts.length + ' \u2014 at least 2 are needed to plot.');
      } else {
        var w = 600, h = 190, pad = 22;
        var vals = pts.map(function (p) { return Number(p.equity); });
        var hi = Math.max.apply(null, vals), lo = Math.min.apply(null, vals);
        var range = hi - lo || 1;
        var coords = vals.map(function (v, i) {
          var x = pad + (i / (vals.length - 1)) * (w - pad * 2);
          var y = pad + (hi - v) / range * (h - pad * 2);
          return x.toFixed(1) + ',' + y.toFixed(1);
        });
        svg.innerHTML = '<polyline fill="none" stroke="var(--lt-accent2)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="' + coords.join(' ') + '"/><line x1="' + pad + '" y1="' + (h - pad) + '" x2="' + (w - pad) + '" y2="' + (h - pad) + '" stroke="#252D42" stroke-width="1"/>';
        text('wsEquityCurveMeta', 'Points: ' + pts.length + ' \u00b7 range ' + lo.toFixed(2) + ' to ' + hi.toFixed(2));
      }
    }

    // activity counts
    var c = s.counts || {};
    var host = document.getElementById('wsCounts');
    if (host) {
      var tiles = [
        ['Decisions', c.decisions == null ? '\u2014' : c.decisions],
        ['Orders', c.orders == null ? '\u2014' : c.orders],
        ['Fills', c.fills == null ? '\u2014' : c.fills],
        ['Open positions', (s.open_positions || []).length],
      ];
      host.innerHTML = tiles.map(function (t) {
        return '<div class="lt-count-tile"><span>' + t[0] + '</span><strong>' + String(t[1]) + '</strong></div>';
      }).join('');
    }

    // trade history table from the latest ledger positions
    var positions = s.positions || [];
    var body = document.getElementById('wsTradesBody');
    var meta = document.getElementById('wsTradesMeta');
    var stateFilter = 'all';
    function renderRows() {
      if (!body) { return; }
      var rows = positions.filter(function (p) {
        if (stateFilter === 'open') { return !p.close_time_utc; }
        if (stateFilter === 'closed') { return !!p.close_time_utc; }
        return true;
      });
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="9"><div class="lt-th-empty">No positions recorded for this filter yet.</div></td></tr>';
      } else {
        body.innerHTML = rows.map(function (p) {
          var pnl = p.realized_pnl;
          var closed = !!p.close_time_utc;
          var pnlCls = pnl == null ? 'muted' : (Number(pnl) >= 0 ? 'pos' : 'neg');
          var pnlText = pnl == null ? '\u2014' : ((Number(pnl) >= 0 ? '+' : '') + Number(pnl).toFixed(2));
          return '<tr>'
            + '<td>' + shortTime(p.open_time_utc) + '</td>'
            + '<td>' + (closed ? shortTime(p.close_time_utc) : '<span class="muted">open</span>') + '</td>'
            + '<td>' + (p.side ? String(p.side) : '\u2014') + '</td>'
            + '<td class="num">' + (p.volume == null ? '\u2014' : Number(p.volume).toFixed(2)) + '</td>'
            + '<td class="num">' + (p.open_price == null ? '\u2014' : Number(p.open_price).toFixed(2)) + '</td>'
            + '<td class="num">' + (p.close_price == null ? '<span class="muted">\u2014</span>' : Number(p.close_price).toFixed(2)) + '</td>'
            + '<td class="num ' + pnlCls + '">' + pnlText + '</td>'
            + '<td>' + (p.state ? String(p.state).replace(/_/g, ' ') : (closed ? 'closed' : 'open')) + '</td>'
            + '<td>' + (p.position_id ? String(p.position_id) : '\u2014') + '</td>'
            + '</tr>';
        }).join('');
      }
      if (meta) {
        meta.textContent = 'Showing ' + rows.length + ' of ' + positions.length + ' positions from the read-only ledger state.';
      }
    }
    renderRows();
    var filterButtons = document.querySelectorAll('.lt-th-tabs .lt-tab');
    Array.prototype.forEach.call(filterButtons, function (btn) {
      btn.addEventListener('click', function () {
        stateFilter = btn.getAttribute('data-th-filter') || 'all';
        Array.prototype.forEach.call(filterButtons, function (b) {
          var on = b === btn;
          b.classList.toggle('active', on);
          b.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        renderRows();
      });
    });
  }).catch(function (e) {
    tone('wsPerfStatus', false);
    text('wsPerfStatus', 'UNAVAILABLE');
    text('wsEquityMeta', String(e && e.message ? e.message : e));
  });
})();
"""


def _trade_history_topbar_html() -> str:
    return """<header class="lt-topbar" role="banner">
  <div class="lt-topbar-left">
    <h1 class="lt-title">Trade History</h1>
    <p class="lt-subtitle">Performance &amp; Analytics · closed trades, positions and ledger records</p>
  </div>
  <div class="lt-topbar-mid" aria-label="Page status">
    <span class="intel-chip tone-neutral" id="wsPerfStatus">PENDING</span>
    <span class="lt-chip lt-chip-demo">DEMO ONLY</span>
    <span class="intel-chip tone-red">AI CANNOT EXECUTE</span>
    <span class="lt-updated">BUILD <b id="wsVersionChip">—</b></span>
  </div>
  <div class="lt-topbar-right controls">
    <a class="btn btn-primary" href="/live-trading">Live Trading</a>
    <a class="btn btn-ghost" href="/">Dashboard</a>
  </div>
</header>"""


def _trade_history_main_html() -> str:
    return """<main class="lt-main lt-th-main" id="mainWorkspace">
  <a class="skip-link" href="#mainWorkspace">Skip to main content</a>
  <section class="lt-overview" aria-label="Performance summary">
    <div class="lt-metric">
      <span class="lt-metric-label">Equity</span>
      <strong class="lt-metric-value" id="wsEquity">&mdash;</strong>
      <span class="lt-metric-sub" id="wsEquityMeta">PENDING</span>
    </div>
    <div class="lt-metric">
      <span class="lt-metric-label">Daily P&amp;L</span>
      <strong class="lt-metric-value" id="wsPnl">&mdash;</strong>
      <span class="lt-metric-sub" id="wsPnlMeta">PENDING</span>
    </div>
    <div class="lt-metric">
      <span class="lt-metric-label">Drawdown</span>
      <strong class="lt-metric-value" id="wsDrawdown">&mdash;</strong>
      <span class="lt-metric-sub" id="wsDrawdownMeta">PENDING</span>
    </div>
    <div class="lt-metric">
      <span class="lt-metric-label">Win rate <span class="lt-info" title="Closed demo trades only. Wins divided by closed trades.">?</span></span>
      <strong class="lt-metric-value" id="wsWinRate">&mdash;</strong>
      <span class="lt-metric-sub" id="wsWinRateSub">No closed demo trades yet</span>
    </div>
  </section>

  <section class="lt-card" aria-label="Equity curve">
    <div class="lt-card-head">
      <div>
        <p class="lt-eyebrow">Performance</p>
        <h2 class="lt-card-title">Equity Curve</h2>
        <p class="lt-card-sub">Built from the persisted ledger equity curve. No values are estimated or invented.</p>
      </div>
      <span class="lt-meta" id="wsEquityCurveMeta">PENDING</span>
    </div>
    <svg class="lt-th-curve" id="wsEquityCurve" viewBox="0 0 600 190" role="img" aria-label="Equity curve chart"></svg>
  </section>

  <section class="lt-card" aria-label="Trade history">
    <div class="lt-card-head lt-th-head">
      <div>
        <p class="lt-eyebrow">Ledger records</p>
        <h2 class="lt-card-title">Trade History</h2>
        <p class="lt-card-sub">Latest positions from the read-only ledger state, including open exposure and closed trades.</p>
      </div>
      <div class="lt-th-tabs lt-tabs" role="tablist" aria-label="Filter trades">
        <button class="lt-tab active" type="button" role="tab" aria-selected="true" data-th-filter="all">All</button>
        <button class="lt-tab" type="button" role="tab" aria-selected="false" data-th-filter="closed">Closed</button>
        <button class="lt-tab" type="button" role="tab" aria-selected="false" data-th-filter="open">Open</button>
      </div>
    </div>
    <p class="lt-meta" id="wsTradesMeta">PENDING</p>
    <div class="lt-th-table-wrap">
      <table class="lt-th-table">
        <thead><tr><th>Opened (local)</th><th>Closed (local)</th><th>Side</th><th class="num">Size</th><th class="num">Entry</th><th class="num">Exit</th><th class="num">Realized P/L</th><th>Status</th><th>Position ID</th></tr></thead>
        <tbody id="wsTradesBody"><tr><td colspan="9"><div class="lt-th-empty">Loading trade history…</div></td></tr></tbody>
      </table>
    </div>
  </section>
</main>"""


def _trade_history_rail_html() -> str:
    return """<aside class="lt-rail" aria-label="Performance context">
  <section class="lt-rail-card" aria-label="Activity counts">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Activity Snapshot</h2>
      <span class="lt-chip lt-chip-demo">READ ONLY</span>
    </div>
    <div class="lt-count-grid" id="wsCounts">PENDING</div>
    <p class="lt-meta">Counts come from the read-only live ledger state.</p>
  </section>

  <section class="lt-rail-card" aria-label="Analytics not yet available">
    <div class="lt-rail-head">
      <h2 class="lt-card-title">Analytics Gaps</h2>
      <span class="intel-chip tone-amber">UNAVAILABLE</span>
    </div>
    <p class="lt-ai-summary-text" style="margin-top:10px">Win rate, profit factor, expectancy, Sharpe, Sortino, performance by regime/session/confidence, prediction calibration and AI-vs-deterministic agreement require a closed-trade analytics dataset/report and are <span class="intel-chip tone-amber">UNAVAILABLE</span> here.</p>
    <p class="lt-meta">The preserved static report dashboard (<code>python -m goldbot.dashboard</code>) remains the offline report surface. Nothing here is invented.</p>
  </section>

  <section class="lt-rail-card" aria-label="Related pages">
    <div class="lt-rail-head"><h2 class="lt-card-title">Related Pages</h2></div>
    <div class="lt-quick-links">
      <a href="/live-trading"><span>Trading records &amp; evidence</span><span>&rarr;</span></a>
      <a href="/policies"><span>Adaptive Policies</span><span>&rarr;</span></a>
      <a href="/operations"><span>System Operations</span><span>&rarr;</span></a>
    </div>
  </section>
</aside>"""


def build_trade_history_body(*, sidebar_html: str, footer_html: str) -> str:
    topbar = _trade_history_topbar_html()
    shell = '<div class="lt-shell lt-th-shell">' + _trade_history_main_html() + "\n" + _trade_history_rail_html() + "</div>"
    return "".join([sidebar_html, "\n", topbar, "\n", shell, "\n", footer_html, "\n"])

# ============================================================================
# Application themes (all dark except the single Daylight light palette)
# ============================================================================

THEME_BOOT = r"""
(function () {
  try {
    var allowed = ['midnight', 'obsidian', 'aurora', 'ember', 'daylight'];
    var key = 'goldbot.theme';
    var saved = localStorage.getItem(key);
    if (!saved || allowed.indexOf(saved) === -1) { saved = 'midnight'; }
    document.documentElement.setAttribute('data-theme', saved);
  } catch (e) {
    document.documentElement.setAttribute('data-theme', 'midnight');
  }
})();
"""

THEME_CSS = r"""
/* ---- Theme tokens ---- */
html[data-theme="midnight"]{
  --th-bg:#0B1020; --th-side:#0E1325; --th-card:#141B2D; --th-surface:#171D30; --th-border:#252D42;
  --th-accent:#8B5CF6; --th-accent2:#A78BFA; --th-text:#F1F2F8; --th-muted:#9298AB;
  --th-pos:#34D399; --th-neg:#F87171; --th-warn:#FBBF24; --th-inset:#0E1325;
  --th-glow1:rgba(139,92,246,.10); --th-glow2:rgba(88,101,242,.07); color-scheme:dark;
}
html[data-theme="obsidian"]{
  --th-bg:#090B0E; --th-side:#0E1116; --th-card:#141820; --th-surface:#1A1F27; --th-border:#2A313D;
  --th-accent:#3B82F6; --th-accent2:#93C5FD; --th-text:#F3F4F6; --th-muted:#9AA3B2;
  --th-pos:#22C55E; --th-neg:#F87171; --th-warn:#FBBF24; --th-inset:#0D1015;
  --th-glow1:rgba(59,130,246,.09); --th-glow2:rgba(255,255,255,.03); color-scheme:dark;
}
html[data-theme="aurora"]{
  --th-bg:#06120F; --th-side:#091B17; --th-card:#0E2620; --th-surface:#123029; --th-border:#1E4138;
  --th-accent:#10B981; --th-accent2:#6EE7B7; --th-text:#ECFDF5; --th-muted:#86A69D;
  --th-pos:#34D399; --th-neg:#FB7185; --th-warn:#FBBF24; --th-inset:#071A16;
  --th-glow1:rgba(16,185,129,.10); --th-glow2:rgba(45,212,191,.06); color-scheme:dark;
}
html[data-theme="ember"]{
  --th-bg:#120C09; --th-side:#1A110D; --th-card:#211712; --th-surface:#2A1E18; --th-border:#3D2D24;
  --th-accent:#F97316; --th-accent2:#FDBA74; --th-text:#FDF6EF; --th-muted:#B3A096;
  --th-pos:#4ADE80; --th-neg:#FB7185; --th-warn:#FBBF24; --th-inset:#180F0B;
  --th-glow1:rgba(249,115,22,.10); --th-glow2:rgba(251,191,36,.05); color-scheme:dark;
}
html[data-theme="daylight"]{
  --th-bg:#F3F4FA; --th-side:#EAEDF6; --th-card:#FFFFFF; --th-surface:#F6F7FC; --th-border:#D9DDEB;
  --th-accent:#6D5BD0; --th-accent2:#6B5DD3; --th-text:#1B2030; --th-muted:#5D6680;
  --th-pos:#15803D; --th-neg:#DC2626; --th-warn:#B45309; --th-inset:#F7F8FC;
  --th-glow1:rgba(109,91,208,.08); --th-glow2:rgba(34,211,238,.05); color-scheme:light;
}

/* Map legacy and modern tokens onto the active theme. */
html[data-theme]{
  --bg:var(--th-bg); --surface:var(--th-card); --panel:var(--th-card); --panel2:var(--th-surface); --border:var(--th-border);
  --text:var(--th-text); --muted:var(--th-muted); --cyan:var(--th-accent2); --amber:var(--th-warn); --green:var(--th-pos); --red:var(--th-neg); --purple:var(--th-accent);
  --cq-bg:var(--th-bg); --cq-surface:var(--th-card); --cq-panel:var(--th-card); --cq-panel-2:var(--th-surface); --cq-border:var(--th-border);
  --cq-text:var(--th-text); --cq-muted:var(--th-muted); --cq-cyan:var(--th-accent2); --cq-amber:var(--th-warn); --cq-green:var(--th-pos); --cq-red:var(--th-neg); --cq-purple:var(--th-accent); --cq-gold:var(--th-warn);
  --home-bg:var(--th-bg); --home-surface:var(--th-card); --home-surface-2:var(--th-surface); --home-elev:var(--th-surface); --home-border:var(--th-border);
  --home-cyan:var(--th-accent2); --home-gold:var(--th-warn); --home-green:var(--th-pos); --home-amber:var(--th-warn); --home-red:var(--th-neg);
}
body.lt-page{
  --lt-bg:var(--th-bg); --lt-side:var(--th-side); --lt-card:var(--th-card); --lt-surface:var(--th-surface); --lt-border:var(--th-border);
  --lt-accent:var(--th-accent); --lt-accent2:var(--th-accent2); --lt-text:var(--th-text); --lt-muted:var(--th-muted);
  --lt-pos:var(--th-pos); --lt-neg:var(--th-neg); --lt-warn:var(--th-warn); --lt-inset:var(--th-inset);
  background:radial-gradient(900px 460px at 10% -10%,var(--th-glow1),transparent 60%),radial-gradient(700px 420px at 95% 0%,var(--th-glow2),transparent 55%),var(--th-bg) !important;
  color:var(--lt-text);
}

/* Shared chrome for both design systems. */
html[data-theme] body{background:radial-gradient(1000px 520px at 10% -10%,var(--th-glow1),transparent 60%),radial-gradient(800px 460px at 95% 0%,var(--th-glow2),transparent 55%),var(--th-bg) !important;color:var(--th-text)}
html[data-theme] .modal{background:var(--th-card) !important;color:var(--th-text) !important;border:1px solid var(--th-border) !important}
html[data-theme] .modal-content{color:var(--th-text)}
html[data-theme] .toast{background:var(--th-surface) !important;color:var(--th-text) !important;border-color:var(--th-border) !important}
html[data-theme] input,html[data-theme] select,html[data-theme] textarea{background:var(--th-surface) !important;color:var(--th-text) !important;border-color:var(--th-border) !important}
html[data-theme] .bell-dropdown{background:var(--th-card) !important;border-color:var(--th-border) !important;color:var(--th-text) !important}

/* Modern desk pages that are not on the Live Trading shell (Setup, Operations, Settings, workspace pages). */
html[data-theme] body:not(.lt-page) .state-strip{background:color-mix(in srgb,var(--th-card) 88%, transparent) !important;border-color:var(--th-border) !important;box-shadow:none !important}
html[data-theme] body:not(.lt-page) .panel,
html[data-theme] body:not(.lt-page) .ws-card,
html[data-theme] body:not(.lt-page) .ws-panel,
html[data-theme] body:not(.lt-page) .intel-card,
html[data-theme] body:not(.lt-page) .intel-panel,
html[data-theme] body:not(.lt-page) .settings-card,
html[data-theme] body:not(.lt-page) .cq-hero-card{background:var(--th-card) !important;border-color:var(--th-border) !important;box-shadow:none !important}
html[data-theme] body:not(.lt-page) .cq-sidebar{background:linear-gradient(180deg,var(--th-side),var(--th-bg)) !important;border-right-color:var(--th-border) !important}
html[data-theme] body:not(.lt-page) .footer{background:transparent !important;border-color:var(--th-border) !important;color:var(--th-muted) !important}
html[data-theme] body:not(.lt-page) .mobile-bottom-nav{background:color-mix(in srgb,var(--th-bg) 94%, transparent) !important;border-color:var(--th-border) !important}
html[data-theme] body:not(.lt-page) .panel-title,
html[data-theme] body:not(.lt-page) .intel-title,
html[data-theme] body:not(.lt-page) .ws-title,
html[data-theme] body:not(.lt-page) .ws-card h3,
html[data-theme] body:not(.lt-page) .intel-card-title,
html[data-theme] body:not(.lt-page) .ws-value,
html[data-theme] body:not(.lt-page) .ws-card p{color:var(--th-text) !important}
html[data-theme] body:not(.lt-page) .panel-subtitle,
html[data-theme] body:not(.lt-page) .muted,
html[data-theme] body:not(.lt-page) .ws-sub,
html[data-theme] body:not(.lt-page) .ws-note,
html[data-theme] body:not(.lt-page) .intel-meta{color:var(--th-muted) !important}
html[data-theme] body:not(.lt-page) .settings-test-result,
html[data-theme] body:not(.lt-page) .note-box,
html[data-theme] body:not(.lt-page) .notice-box,
html[data-theme] body:not(.lt-page) .feedback-item{background:var(--th-surface) !important;border-color:var(--th-border) !important;color:var(--th-text) !important}
html[data-theme] body:not(.lt-page) .profile-select,
html[data-theme] body:not(.lt-page) .spec-row{background:var(--th-surface) !important;border-color:var(--th-border) !important;color:var(--th-text) !important}

/* Live Trading shell tweaks that need variables. */
html[data-theme] body.lt-page .lt-topbar{background:color-mix(in srgb,var(--th-bg) 92%, transparent) !important;border-bottom-color:var(--th-border) !important}
html[data-theme] body.lt-page .lt-th-table th{background:var(--th-surface) !important;color:var(--th-muted) !important}
html[data-theme] body.lt-page .lt-th-table td{border-bottom-color:var(--th-border) !important}
html[data-theme] body.lt-page .lt-topbar .bell-dropdown{background:var(--th-card) !important}
html[data-theme] body.lt-page .lt-rail-card,
html[data-theme] body.lt-page .lt-card,
html[data-theme] body.lt-page .lt-metric{box-shadow:0 8px 24px color-mix(in srgb, var(--th-bg) 30%, transparent) !important}

/* Light palette tuning for surfaces that keep a dark-chart aesthetic by default. */
html[data-theme="daylight"] body.lt-page .lt-topbar{background:rgba(255,255,255,.92) !important}
html[data-theme="daylight"] body.lt-page .lt-tag{background:var(--th-surface) !important}
html[data-theme="daylight"] body.lt-page .lt-th-curve,
html[data-theme="daylight"] body.lt-page .lt-chart-wrap{background:var(--th-inset) !important}
html[data-theme="daylight"] body.lt-page .lt-empty,
html[data-theme="daylight"] body.lt-page .lt-status-cell,
html[data-theme="daylight"] body.lt-page .lt-ai-summary{background:var(--th-surface) !important}
html[data-theme="daylight"] .intel-chip.tone-gold{color:#8A6A0B !important;border-color:#D8C07A !important}

/* Accent-aware sidebar and intel rows across every palette. */
html[data-theme] .cq-side-nav a:hover,
html[data-theme] .cq-side-nav a:focus-visible{color:var(--th-text) !important;background:color-mix(in srgb,var(--th-accent) 10%,transparent) !important;border-color:color-mix(in srgb,var(--th-accent) 25%,transparent) !important}
html[data-theme] .cq-side-nav a.active{color:var(--th-text) !important;background:color-mix(in srgb,var(--th-accent) 16%,transparent) !important;border-color:color-mix(in srgb,var(--th-accent) 42%,transparent) !important}
html[data-theme] .intel-row{background:transparent !important;border-bottom-color:var(--th-border) !important}
html[data-theme] .intel-row .intel-key{color:var(--th-muted) !important}
html[data-theme] .intel-row .intel-val{color:var(--th-text) !important}
"""


def theme_boot_tag() -> str:
    return "<script>" + THEME_BOOT + "</script>"
