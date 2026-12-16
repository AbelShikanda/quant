"""Build a sanitized, static GitHub Pages preview (stdlib + the version reader).

The preview is informational only: it never reads the trading ledger, account
settings, feedback store, intelligence stores, secrets or runtime files. It
contains no live data, no JavaScript, no forms and no execution controls.

Usage:
    python tools/build_pages.py --out dist/pages
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "goldbot" / "web"
SCREENSHOT_DIR = REPO_ROOT / "docs" / "pages-assets" / "screenshots"
TOOLS_DIR = REPO_ROOT / "tools"
SCREENSHOTS = [
    {
        "file": "01-home-overview.jpg",
        "group": "Home / Overview",
        "title": "Command desk, profile, mission & readiness",
        "caption": "Premium full-width command header with service pills, frozen execution control dock, account profile, demo-to-live mission gates, masked demo login fields, agent readiness steps and the 9-stage advisory-only architecture.",
    },
    {
        "file": "02-home-architecture-vitals.jpg",
        "group": "Home / Overview",
        "title": "Agent Architecture & Execution Vitals",
        "caption": "Nine pipeline stages clearly separate deterministic stages from advisory Intelligence/Prediction and deterministic Execution. Execution vitals use a full-width responsive metric grid.",
    },
    {
        "file": "03-home-decision-chart.jpg",
        "group": "Home / Overview",
        "title": "Manager, Decision Anatomy & market chart",
        "caption": "Decision Anatomy (fundamentals, technicals, fusion, overseer, blocker) is separated from AI advisory and Prediction context; the animated orb and cycle line sit beside it above a large XAUUSD candle chart using synthetic demo bars.",
    },
    {
        "file": "04-home-intelligence.jpg",
        "group": "Home / Overview",
        "title": "Quant Intelligence overview",
        "caption": "A structured intelligence summary: primary AI assessment card, predictions/calibration, policy registry, data coverage, research and services/governance, with links to dedicated workspaces.",
    },
    {
        "file": "05-intelligence.jpg",
        "group": "Dedicated workspaces",
        "title": "Market Intelligence",
        "caption": "Observed snapshot data separated from deterministic context and AI commentary. Unsupported feeds (H1/D1, yields, ETF flows, COT, news) are explicitly listed as unavailable rather than fabricated.",
    },
    {
        "file": "06-predictions.jpg",
        "group": "Dedicated workspaces",
        "title": "Predictions & calibration",
        "caption": "Multi-horizon baseline probabilities, separate calibration state, immutable history and honest INSUFFICIENT_DATA labels below the sample threshold.",
    },
    {
        "file": "07-research.jpg",
        "group": "Dedicated workspaces",
        "title": "Research Laboratory",
        "caption": "Reproducible immutable research runs with explicit gaps for autonomous scheduling and agents that are not yet implemented.",
    },
    {
        "file": "08-policies.jpg",
        "group": "Dedicated workspaces",
        "title": "Adaptive Policies",
        "caption": "Active baseline policy, shadow registry, audit events and immutable protected risk/execution parameters. Promotion remains human-gated.",
    },
    {
        "file": "09-performance.jpg",
        "group": "Dedicated workspaces",
        "title": "Performance & Analytics",
        "caption": "Ledger-backed performance snapshot with unavailable closed-trade analytics clearly labelled instead of estimated.",
    },
    {
        "file": "10-ai-models.jpg",
        "group": "AI configuration & operations",
        "title": "AI & Models",
        "caption": "AI availability, configured provider, last connection test, sanitized gateway state, Test AI Connection and Refresh AI Panels actions. Advisory-only boundary is shown prominently.",
    },
    {
        "file": "11-settings-ai.jpg",
        "group": "AI configuration & operations",
        "title": "Settings — AI integration",
        "caption": "OpenCode Go compatible configuration with write-only API key field, timeout/retry/budget controls, Test AI Connection and Refresh AI Panels. Keys are never returned to the browser.",
    },
    {
        "file": "12-operations.jpg",
        "group": "AI configuration & operations",
        "title": "System Operations",
        "caption": "Read-only deployment status, execution authority, sanitized model gateway, active policy and service health.",
    },
    {
        "file": "13-mobile-overview.jpg",
        "group": "Mobile experience",
        "title": "Mobile overview & bottom navigation",
        "caption": "Responsive full-width mobile layout with touch-friendly command controls, collapsible navigation behaviour and persistent bottom navigation (Overview, Live, Intelligence, Positions, More).",
    },
]
for _path in (str(REPO_ROOT), str(TOOLS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from verify_public_site import VerifyError, verify_tree  # noqa: E402

FORBIDDEN_MARKERS = (
    "C:\\",
    "AppData",
    "PRINT SHOP",
    "account_login",
    "QUANTMENT_PWA_TOKEN",
    "BEGIN PRIVATE KEY",
    "sk-",
    "token=",
    ".sqlite",
    "/home/",
    "/Users/",
    "order_send(",
    "auto_execute=",
)


class BuildError(RuntimeError):
    """Raised when the static build would leak something or is unsafe."""


def assert_sanitized(text: str, *, where: str) -> None:
    for marker in FORBIDDEN_MARKERS:
        if marker in text:
            raise BuildError(f"sanitization failure in {where}: forbidden marker {marker!r}")


def parse_version_registry_stdlib(path: Path | None = None) -> dict[str, object]:
    """Read the small version registry without PyYAML (CI Pages has stdlib only)."""
    target = path or (REPO_ROOT / "config" / "version.yaml")
    try:
        text = target.read_text(encoding="utf-8")
    except OSError:
        return {
            "application": "0.0.0",
            "api": "v1",
            "scope": "gold.v1",
            "build": {"id": "dev-unstamped", "stamped": False, "commit": None},
            "pages": {"url": None},
        }

    def scalar(key: str) -> str | None:
        match = re.search(rf"^{re.escape(key)}:\s*(.+?)\s*$", text, re.M)
        if not match:
            return None
        raw = match.group(1).split("#", 1)[0].strip()
        if raw in {"", "null", "~"}:
            return None
        return raw.strip('"').strip("'")

    build: dict[str, object] = {
        "id": scalar("  id"),
        "commit": scalar("  commit"),
        "timestamp_utc": scalar("  timestamp_utc"),
        "stamped": bool(scalar("  id")),
    }
    return {
        "application": scalar("application") or "0.0.0",
        "api": scalar("api") or "v1",
        "scope": scalar("scope") or "gold.v1",
        "build": build,
        "pages": {"url": scalar("  url")},
    }


def _version_metadata() -> dict[str, object]:
    try:
        from goldbot import version as app_version

        registry = app_version.load_registry()
        build = app_version.build_info()
        return {
            "application": str(registry.get("application")),
            "api": str(registry.get("api") or "v1"),
            "scope": str(registry.get("scope") or "gold.v1"),
            "build": build,
            "pages": registry.get("pages") or {"url": None},
        }
    except Exception:  # noqa: BLE001 - the static preview must still build without PyYAML
        return parse_version_registry_stdlib()


BASE_CSS = """
:root{color-scheme:dark;--bg:#05070c;--surface:#0b1018;--panel:#0e141d;--border:#1d2a38;--text:#e7edf5;--muted:#8ea0b5;--cyan:#22d3ee;--amber:#f59e0b;--green:#22c55e;--red:#ef4444;--purple:#a855f7;--gold:#f6c453}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(circle at 20% 0%,rgba(34,211,238,.08),transparent 45%),radial-gradient(circle at 85% 10%,rgba(168,85,247,.09),transparent 40%),var(--bg);color:var(--text);font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
a{color:var(--cyan)}a:focus-visible,button:focus-visible{outline:2px solid var(--cyan);outline-offset:2px}
.wrap{width:min(1120px,100%);margin:0 auto;padding:28px 20px 60px}
header.top{display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap;padding:18px 20px;background:var(--surface);border:1px solid var(--border);border-radius:16px}
.brand{display:flex;align-items:center;gap:14px}.mark{width:46px;height:46px;border-radius:50%;border:2px solid var(--gold);display:grid;place-items:center;box-shadow:0 0 24px rgba(34,211,238,.28),inset 0 0 18px rgba(168,85,247,.4)}
.mark span{width:20px;height:20px;border-radius:50%;background:radial-gradient(circle at 38% 32%,#fff,#a855f7 45%,#22d3ee)}
h1{margin:0;font-size:24px;letter-spacing:-.02em}.brand p{margin:2px 0 0;color:var(--muted);font-size:12px}
.badge{display:inline-block;border:1px solid var(--border);border-radius:999px;padding:3px 10px;font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:2px}
.badge.gold{color:#fde68a;border-color:rgba(246,196,83,.45)}.badge.red{color:#fca5a5;border-color:rgba(239,68,68,.45)}.badge.green{color:#86efac;border-color:rgba(34,197,94,.45)}.badge.cyan{color:#a5f3fc;border-color:rgba(34,211,238,.45)}.badge.purple{color:#d8b4fe;border-color:rgba(168,85,247,.45)}
.notice{margin:18px 0;padding:12px 14px;border:1px solid rgba(245,158,11,.4);background:rgba(245,158,11,.07);border-radius:12px;color:#fde68a;font-size:12.5px}
section{margin-top:22px;background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:18px 20px}
h2{margin:0 0 8px;font-size:16px;letter-spacing:.02em}h3{margin:0 0 6px;font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px;margin-top:12px}
.card{border:1px solid var(--border);border-radius:12px;padding:12px;background:#0a0f16;min-width:0}
.card p{margin:4px 0;color:#cbd5e1;font-size:12.5px}.muted{color:var(--muted)}
.flow{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.flow span{border:1px solid var(--border);border-radius:8px;padding:6px 9px;font-size:11.5px;background:#0a0f16}
table{width:100%;border-collapse:collapse;margin-top:10px;font-size:12.5px}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--border);vertical-align:top}th{color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.06em}
ul{margin:8px 0 0;padding-left:18px;color:#cbd5e1;font-size:12.5px}
footer{margin-top:24px;border-top:1px solid var(--border);padding-top:14px;color:var(--muted);font-size:11.5px}
.orb{width:150px;height:150px;margin:8px auto;position:relative;display:grid;place-items:center}
.orb .aura{position:absolute;inset:6px;border-radius:50%;background:radial-gradient(circle at 50% 45%,rgba(168,85,247,.35),rgba(34,211,238,.12) 48%,transparent 72%);filter:blur(10px)}
.orb .ring{position:absolute;inset:8px;border-radius:50%;border:1px dashed rgba(34,211,238,.45);transform:rotate(18deg)}
.orb .core{width:74px;height:74px;border-radius:50%;background:radial-gradient(circle at 38% 32%,#fff,#a855f7 45%,#22d3ee 80%,#12051f);box-shadow:0 0 30px rgba(34,211,238,.35)}
.orb .glint{position:absolute;width:22px;height:10px;border-radius:50%;background:rgba(255,255,255,.75);filter:blur(2px);transform:translate(-16px,-20px) rotate(-18deg)}
.state{display:inline-block;border-radius:999px;padding:2px 8px;font-size:10.5px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;border:1px solid var(--border);color:var(--muted)}
.state.pending{color:#fde68a;border-color:rgba(245,158,11,.4)}.state.unavailable{color:#cbd5e1}.state.insufficient{color:#fdba74;border-color:rgba(245,158,11,.4)}.state.notconfigured{color:#a5f3fc;border-color:rgba(34,211,238,.4)}
@media (max-width:640px){.wrap{padding:16px 12px 40px}header.top{padding:14px}.brand{align-items:flex-start}h1{font-size:20px}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
"""


def _badge(text: str, tone: str) -> str:
    return f'<span class="badge {tone}">{html.escape(text)}</span>'


def _landing(meta: dict[str, object], build_id: str) -> str:
    application = html.escape(str(meta["application"]))
    api = html.escape(str(meta["api"]))
    pages = meta.get("pages") or {}
    pages_url = pages.get("url") if isinstance(pages, dict) else None
    pages_line = (
        f"Pages URL verified: {html.escape(str(pages_url))}"
        if pages_url
        else "Pages URL is unverified in the version registry (null until a GitHub API check succeeds)."
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#05070c">
<meta name="description" content="Quantment Gold Bot: static, sanitized project preview of a quantamental XAUUSD bot. No live trading data.">
<title>Quantment Gold Bot — static project preview</title>
<style>{BASE_CSS}</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div class="brand">
    <div class="mark" aria-hidden="true"><span></span></div>
    <div><h1>QUANTMENT · GOLD BOT</h1><p>Quantamental XAUUSD desk · static, sanitized preview</p></div>
  </div>
  <div>{_badge('DEMO ONLY', 'gold')}{_badge('XAUUSD', 'cyan')}{_badge('LONG ONLY', 'purple')}{_badge('M15 · H4', 'green')}</div>
</header>

<div class="notice" role="note"><strong>PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION.</strong> This static preview contains no live account data, positions, balances, P&amp;L, prices, model confidence or trade signals. It is an informational project showcase, not investment advice. The live dashboard runs only on loopback on the owner's machine.</div>

<section>
  <h2>What this project is</h2>
  <p>A build-in-public implementation of a <strong>quantamental XAUUSD bot</strong>: gold macro fundamentals define <em>what</em> to consider, M15 technicals define <em>when</em> to act, and a rule-based overseer arbitrates. Exits are treated as first-class, especially SELL decisions, and risk exits are veto-immune.</p>
  <div class="flow" aria-label="Pipeline">
    <span>Point-in-time macro data</span><span>Fundamental analyst</span><span>Technical analyst</span><span>Fusion</span><span>Overseer</span><span>Risk engine</span><span>Guarded demo execution</span>
  </div>
  <p class="muted">Advisory intelligence, prediction, research and adaptive policy services are isolated, out-of-process and read-only with respect to execution.</p>
</section>

<section>
  <h2>AI boundary</h2>
  <div class="grid">
    <div class="card"><h3>Execution authority</h3><p>The deterministic engine owns entries, exits, sizing, SL/TP, risk limits and kill switches.</p></div>
    <div class="card"><h3>AI role</h3><p>AI is advisory only. It cannot execute, size, block, exit, change scope or alter risk.</p></div>
    <div class="card"><h3>Failure behaviour</h3><p>No provider, outage, exhausted budget, invalid output or crashed service leaves the deterministic engine unchanged.</p></div>
  </div>
</section>

<section>
  <h2>Risk defaults (standard profile)</h2>
  <table>
    <thead><tr><th>Limit</th><th>Default</th><th>Notes</th></tr></thead>
    <tbody>
      <tr><td>Risk per trade</td><td>0.25% of equity</td><td>Base risk</td></tr>
      <tr><td>Minimum-lot risk guard</td><td>1.25% of equity</td><td>Protects against oversized minimum lots</td></tr>
      <tr><td>Bot leverage cap</td><td>5:1</td><td>Standard profile only</td></tr>
      <tr><td>Daily loss halt</td><td>1.5% of equity</td><td>Veto-immune</td></tr>
      <tr><td>Maximum drawdown</td><td>8% of equity</td><td>Flatten / halt</td></tr>
    </tbody>
  </table>
  <p class="muted">A separate high-risk <code>micro_100</code> override exists for a $100 account and is explicitly not promotion-eligible. One normal stop there is a double-digit account loss.</p>
</section>

<section>
  <h2>Honest evidence labels</h2>
  <div class="grid">
    <div class="card"><h3>Mechanically validated</h3><p>A machine checked it and the evidence is stored in the repository report.</p></div>
    <div class="card"><h3>Human judgment</h3><p>A human must decide; the validator can only check mechanical proxies.</p></div>
    <div class="card"><h3>Not validatable at design time</h3><p>Cannot be settled until runtime or out-of-sample data exists.</p></div>
  </div>
  <p class="muted">No human-judgment item is reported as mechanically validated. Promotion to real money requires demo evidence, 100+ trades, positive after-cost performance, bounded drawdown, drills and recorded sign-off.</p>
</section>

<section>
  <h2>Explore the application walkthrough</h2>
  <p><a href="./walkthrough/"><strong>Open the client walkthrough with screenshots →</strong></a> — a guided tour of the Home overview, Architecture & Vitals, Decision Centre, Chart, Quant Intelligence, Predictions, Research, Policies, Performance, AI Settings, Operations and mobile experience.</p>
  <p style="margin-top:14px"><a href="./walkthrough/"><img src="./assets/screenshots/01-home-overview.jpg" alt="Quantment Home overview screenshot — sanitized synthetic demo data" loading="lazy" style="display:block;width:100%;height:auto;border:1px solid var(--border);border-radius:14px;box-shadow:0 18px 40px rgba(0,0,0,.3)"></a></p>
  <p class="muted">All screenshots use a sanitized synthetic demo fixture and masked account fields. No live account, ledger, prediction or AI data is shown.</p>
  <p><a href="./preview/">Open the static UI preview</a> — a no-JavaScript illustration of the identity, information architecture and honest state labels. It is explicitly labelled illustrative and contains no live values.</p>
  <p class="muted">Version {application} · API {api} · build {html.escape(build_id)} · {pages_line}</p>
</section>

<footer>
  <p>Static, sanitized build. No ledger reads, account credentials, tokens, feedback attachments, positions, P&amp;L or AI output are included.</p>
  <p>DEMO ONLY. No real-money trading is authorized by this site. Risk exits remain veto-immune. Not investment advice.</p>
</footer>
</div>
</body>
</html>
"""


def _preview(build_id: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#05070c">
<meta name="description" content="Illustrative static UI preview for the Quantment Gold Bot. No live data.">
<title>Quantment UI preview — illustrative, no live data</title>
<style>{BASE_CSS}</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div class="brand">
    <div class="mark" aria-hidden="true"><span></span></div>
    <div><h1>GOLD BOT <span style="font-size:11px;border:1px solid rgba(34,211,238,.4);border-radius:999px;padding:2px 8px;color:#22d3ee;letter-spacing:.16em">QUANTMENT</span></h1><p>AI-Enhanced Quant Intelligence · static UI preview</p></div>
  </div>
  <div><a href="../">← Project overview</a></div>
</header>

<div class="notice" role="note"><strong>PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION.</strong> <strong>ILLUSTRATIVE ONLY — NOT LIVE DATA.</strong> This static preview exists to show layout, identity and honest state vocabulary. It contains no prices, balances, positions, probabilities, confidence scores, hit rates or trade signals. Buttons and forms from the live dashboard are intentionally absent.</div>

<section>
  <h2>Manager orb &amp; identity</h2>
  <div class="grid">
    <div class="card" style="text-align:center">
      <div class="orb" aria-hidden="true"><div class="aura"></div><div class="ring"></div><div class="core"></div><div class="glint"></div></div>
      <p><span class="state unavailable">IDLE</span></p>
      <p class="muted">The live orb reflects the deterministic managerial decision state; this static mark is decorative.</p>
    </div>
    <div class="card"><h3>Palette</h3><p>Cyan · amber · green · red · purple · gold on a dark local-first surface.</p><p class="muted">Contrast, focus rings and reduced-motion rules are part of the live UI.</p></div>
    <div class="card"><h3>Authority markers</h3><p><span class="state notconfigured">ADVISORY ONLY</span> <span class="state insufficient">AI CANNOT EXECUTE</span></p><p class="muted">The deterministic engine remains the sole execution authority.</p></div>
  </div>
</section>

<section>
  <h2>Quant Intelligence — honest state vocabulary</h2>
  <div class="grid">
    <div class="card"><h3>AI Intelligence</h3><p><span class="state pending">PENDING</span></p><p class="muted">Waiting for the first refresh. No assessment text is invented.</p></div>
    <div class="card"><h3>Predictions</h3><p><span class="state insufficient">INSUFFICIENT_DATA</span></p><p class="muted">Below the minimum resolved-sample count; raw probabilities are not presented as calibrated.</p></div>
    <div class="card"><h3>Policy Registry</h3><p><span class="state notconfigured">HUMAN-GATED</span></p><p class="muted">Shadow evidence plus explicit human approval; AI actors are refused.</p></div>
    <div class="card"><h3>Research Engine</h3><p><span class="state unavailable">UNAVAILABLE</span></p><p class="muted">Shown when no reproducible as-of run exists. Small samples stay labelled.</p></div>
    <div class="card"><h3>Data Coverage</h3><p><span class="state unavailable">H1 · D1 UNAVAILABLE</span></p><p class="muted">Not collected in v1. M15 execution and H4 context are the supported layers.</p></div>
    <div class="card"><h3>Services &amp; Governance</h3><p><span class="state pending">PENDING</span></p><p class="muted">Optional services report their own health; the dashboard never pretends they are up.</p></div>
  </div>
</section>

<section>
  <h2>Information architecture</h2>
  <ul>
    <li>State strip, account profile and mission gates</li>
    <li>Account &amp; login verification (local only)</li>
    <li>Agent steps and execution vitals</li>
    <li>Manager orb, decision anatomy and opportunity panel</li>
    <li>XAUUSD candles, live positions and evidence</li>
    <li>Read-only agent terminal</li>
    <li>Quant Intelligence: AI, predictions, policies, coverage, research, services</li>
    <li>Local feedback and issue log</li>
  </ul>
</section>

<footer>
  <p>Static preview · build {html.escape(build_id)} · no JavaScript · no forms · no execution controls.</p>
  <p>DEMO ONLY. Not investment advice. The live dashboard is loopback-only and unauthenticated; remote access requires the documented HTTPS/token proxy.</p>
</footer>
</div>
</body>
</html>
"""


def _walkthrough(build_id: str) -> str:
    gallery_css = """
.wt-wrap{width:min(1180px,100%);margin:0 auto;padding:28px 20px 60px}
.wt-top{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:18px}
.wt-top a{color:#a5f3fc;font-weight:700;text-decoration:none}
.wt-hero{background:linear-gradient(160deg,rgba(15,22,33,.94),rgba(8,12,19,.96));border:1px solid var(--border);border-radius:18px;padding:24px}
.wt-hero h1{margin:0 0 8px;font-size:clamp(24px,4vw,36px);letter-spacing:-.03em}
.wt-hero p{margin:8px 0;color:#cbd5e1;max-width:860px;line-height:1.65}
.wt-badges{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0}
.wt-group{margin-top:34px}
.wt-group h2{font-size:20px;margin:0 0 4px;letter-spacing:-.01em}
.wt-group>.muted{margin:0 0 14px}
.wt-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
.wt-card{margin:0;background:linear-gradient(160deg,rgba(15,22,33,.92),rgba(8,12,19,.95));border:1px solid var(--border);border-radius:16px;overflow:hidden;box-shadow:0 16px 36px rgba(0,0,0,.22)}
.wt-card.wide{grid-column:1/-1}
.wt-card img{display:block;width:100%;height:auto;border-bottom:1px solid rgba(148,163,184,.14);background:#05070c}
.wt-card figcaption{padding:14px 16px 16px}
.wt-card strong{display:block;font-size:14px;color:#f1f5f9;margin-bottom:5px}
.wt-card span{display:block;color:#9fb0c5;font-size:12px;line-height:1.6}
.wt-mobile{max-width:360px;margin:0 auto}
.wt-mobile img{border:1px solid var(--border);border-bottom:0;border-radius:16px 16px 0 0}
.wt-note{margin-top:26px;border:1px solid rgba(167,139,250,.28);background:rgba(167,139,250,.06);border-radius:14px;padding:14px 16px;color:#d8ccff;font-size:12.5px;line-height:1.6}
@media (max-width:760px){.wt-grid{grid-template-columns:1fr}.wt-wrap{padding:16px 12px 40px}.wt-hero{padding:18px}}
"""
    groups: list[str] = []
    seen: list[str] = []
    for item in SCREENSHOTS:
        if item["group"] not in seen:
            seen.append(item["group"])
    for group in seen:
        cards = []
        for item in SCREENSHOTS:
            if item["group"] != group:
                continue
            src = f"../assets/screenshots/{item['file']}"
            classes = "wt-card wide" if group == "Home / Overview" else "wt-card"
            if group == "Mobile experience":
                classes += " wt-mobile"
            cards.append(
                f'<figure class="{classes}"><img src="{src}" alt="{html.escape(item["title"])} — sanitized synthetic demo screenshot" loading="lazy">'
                f'<figcaption><strong>{html.escape(item["title"])}</strong><span>{html.escape(item["caption"])}</span></figcaption></figure>'
            )
        groups.append(
            f'<section class="wt-group"><h2>{html.escape(group)}</h2>'
            f'<p class="muted">Screenshots captured from a loopback dashboard using a sanitized synthetic demo fixture; account login fields are masked and no live data or secrets are present.</p>'
            f'<div class="wt-grid">{"".join(cards)}</div></section>'
        )
    body = "".join(groups)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#05070c">
<meta name="description" content="Quantment Gold Bot client walkthrough — screenshots of the premium dark trading intelligence dashboard, architecture, AI settings and mobile experience. Sanitized static preview, no live data.">
<title>Quantment Gold Bot — client walkthrough</title>
<style>{BASE_CSS}{gallery_css}</style>
</head>
<body>
<div class="wt-wrap">
  <div class="wt-top">
    <div class="brand"><div class="mark" aria-hidden="true"><span></span></div><div><strong>QUANTMENT · GOLD BOT</strong><div class="muted" style="font-size:11px">Client application walkthrough</div></div></div>
    <div><a href="../">← Project overview</a></div>
  </div>
  <div class="wt-hero">
    <div class="wt-badges">{_badge('PUBLIC PREVIEW', 'gold')}{_badge('STATIC PREVIEW', 'cyan')}{_badge('DEMO ONLY', 'green')}{_badge('AI ADVISORY ONLY', 'purple')}</div>
    <h1>Quantment — institutional XAUUSD trading intelligence desk</h1>
    <p><strong>PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION.</strong> This walkthrough presents a sanitized static view of the premium dark dashboard: the deterministic trading engine, advisory AI intelligence, predictions and calibration, reproducible research, adaptive policy registry, AI configuration, operations and mobile PWA experience.</p>
    <p>The existing deterministic execution path is unchanged and hash-pinned. AI can never place, block, size or exit trades. Every screenshot below was captured with synthetic demo data and masked login fields.</p>
    <p class="muted">Build {html.escape(build_id)} · no JavaScript · no forms · no live account, ledger, prediction or AI data.</p>
  </div>
  {body}
  <div class="wt-note"><strong>Authority boundary:</strong> deterministic engine owns entries, exits, sizing, SL/TP, risk limits and kill switches. AI intelligence is advisory-only and isolated from execution. This public site contains no credentials, SQLite databases, ledger rows, account identifiers or model keys.</div>
  <footer><p>Static, sanitized build · <a href="../">Quantment overview</a> · <a href="../preview/">Static UI preview</a></p></footer>
</div>
</body>
</html>"""


def _not_found() -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Not found — Quantment static preview</title><style>{BASE_CSS}</style></head>
<body><div class="wrap"><section><h2>Page not found</h2><p>This sanitized static preview has no page at that address.</p><p><a href="/">Return to the project overview</a></p></section></div></body></html>
"""


def _write(path: Path, content: str) -> None:
    assert_sanitized(content, where=str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def build(out_dir: Path) -> dict[str, object]:
    out_dir = out_dir.resolve()
    if out_dir == REPO_ROOT or REPO_ROOT == out_dir.parent:
        raise BuildError("refusing to build into the repository root")
    if ".git" in out_dir.parts:
        raise BuildError("refusing to build inside .git")
    meta = _version_metadata()
    build_info = meta.get("build") or {}
    build_id = str(build_info.get("id") or "dev-unstamped")
    out_dir.mkdir(parents=True, exist_ok=True)
    _write(out_dir / "index.html", _landing(meta, build_id))
    _write(out_dir / "preview" / "index.html", _preview(build_id))
    _write(out_dir / "walkthrough" / "index.html", _walkthrough(build_id))
    _write(out_dir / "404.html", _not_found())
    _write(out_dir / ".nojekyll", "")
    assets = out_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name in ("icon-192.png", "icon-512.png", "apple-touch-icon.png"):
        source = WEB_DIR / name
        if not source.exists():
            raise BuildError(f"missing PWA icon: {source}")
        shutil.copyfile(source, assets / name)
    shots_dir = assets / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    for item in SCREENSHOTS:
        source = SCREENSHOT_DIR / item["file"]
        if not source.exists():
            raise BuildError(f"missing walkthrough screenshot: {source}")
        shutil.copyfile(source, shots_dir / item["file"])
    timestamp = datetime.now(timezone.utc)
    source_date_epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if source_date_epoch:
        try:
            timestamp = datetime.fromtimestamp(int(source_date_epoch), timezone.utc)
        except (ValueError, OSError, OverflowError):
            timestamp = datetime.now(timezone.utc)
    manifest = {
        "static_preview": True,
        "preview": True,
        "live_data": False,
        "application": meta.get("application"),
        "api": meta.get("api"),
        "scope": meta.get("scope"),
        "build": build_info,
        "pages_url": (meta.get("pages") or {}).get("url") if isinstance(meta.get("pages"), dict) else None,
        "generated_at_utc": timestamp.isoformat(),
        "note": "Sanitized static preview. No ledger/account/AI data is included.",
    }
    _write(out_dir / "version.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    _write(out_dir / "build.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    text_files = [
        out_dir / "index.html",
        out_dir / "preview" / "index.html",
        out_dir / "walkthrough" / "index.html",
        out_dir / "404.html",
    ]
    digest = hashlib.sha256()
    for path in text_files:
        digest.update(path.read_bytes())
    try:
        verified = verify_tree(out_dir)
    except VerifyError as exc:
        raise BuildError(f"public-site verification failed: {exc}") from exc
    return {
        "out": str(out_dir),
        "files": verified,
        "content_hash": digest.hexdigest(),
        "build_id": build_id,
        "pages_url": manifest["pages_url"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tools/build_pages.py")
    parser.add_argument("--out", default=str(REPO_ROOT / "dist" / "pages"))
    args = parser.parse_args(argv)
    try:
        result = build(Path(args.out))
    except BuildError as exc:
        print(f"build_pages refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
