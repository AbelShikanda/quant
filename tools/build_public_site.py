"""Build a sanitized, static GitHub Pages preview (stdlib + the version reader).

The preview is informational only: it never reads the trading ledger, account
settings, feedback store, intelligence stores, secrets or runtime files. It
contains no live data, no JavaScript, no forms and no execution controls.

Usage:
    python tools/build_public_site.py --out dist/pages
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
        "caption": "Full-width command header with service pills, frozen execution control dock, account profile, demo-to-live mission gates, masked demo login fields, agent readiness steps and the advisory-only architecture.",
    },
    {
        "file": "02-home-architecture-vitals.jpg",
        "group": "Operations & architecture",
        "title": "Agent Architecture & Execution Vitals",
        "caption": "Nine pipeline stages separate deterministic stages from advisory Intelligence/Prediction and deterministic Execution. Execution vitals use a responsive metric grid.",
    },
    {
        "file": "03-home-decision-chart.jpg",
        "group": "Live Trading / Decision desk",
        "title": "AI Decision Manager, Decision anatomy & market chart",
        "caption": "The centred manager orb sits below its readout, Decision Anatomy shows scores and weighted contributions separately, and the live chart shows the M15 execution series with H4 context.",
    },
    {
        "file": "04-home-intelligence.jpg",
        "group": "Live Trading / Decision desk",
        "title": "Prediction Recommendation evidence gate",
        "caption": "A collapsible recommendation section shows the primary horizon, the reason a recommendation is not yet available, independent-sample evidence and every mandatory requirement with PASS / FAIL / BLOCKED status.",
    },
    {
        "file": "05-intelligence.jpg",
        "group": "Dedicated workspaces",
        "title": "Market Intelligence",
        "caption": "Observed snapshot data separated from deterministic context and AI commentary. Unsupported feeds are explicitly listed as unavailable rather than fabricated.",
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
        "caption": "Responsive mobile layout with touch-friendly controls, collapsible navigation behaviour and persistent bottom navigation.",
    },
]
THEMES = [
    {"id": "midnight", "name": "Midnight", "tag": "Violet on deep navy", "note": "The default Quantment desk theme."},
    {"id": "obsidian", "name": "Obsidian", "tag": "Blue on graphite", "note": "A cool, restrained high-contrast terminal."},
    {"id": "aurora", "name": "Aurora", "tag": "Emerald on forest black", "note": "A calmer green-led research palette."},
    {"id": "ember", "name": "Ember", "tag": "Amber on warm charcoal", "note": "A warm gold-focused macro desk."},
    {"id": "daylight", "name": "Daylight", "tag": "Indigo on light workspace", "note": "A bright light-mode desk for daytime review."},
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
:root,[data-theme="midnight"]{
  --bg:#0B1020;--side:#0E1325;--card:#141B2D;--surface:#171D30;--border:#252D42;
  --accent:#8B5CF6;--accent2:#A78BFA;--text:#F1F2F8;--muted:#9298AB;
  --pos:#34D399;--neg:#F87171;--warn:#FBBF24;--inset:#0E1325;--gold:#FBBF24;
  --glow1:rgba(139,92,246,.14);--glow2:rgba(88,101,242,.08);
}
[data-theme="obsidian"]{
  --bg:#090B0E;--side:#0E1116;--card:#141820;--surface:#1A1F27;--border:#2A313D;
  --accent:#3B82F6;--accent2:#93C5FD;--text:#F3F4F6;--muted:#9AA3B2;
  --pos:#22C55E;--neg:#F87171;--warn:#FBBF24;--inset:#0D1015;--gold:#FBBF24;
  --glow1:rgba(59,130,246,.12);--glow2:rgba(255,255,255,.03);
}
[data-theme="aurora"]{
  --bg:#06120F;--side:#091B17;--card:#0E2620;--surface:#123029;--border:#1E4138;
  --accent:#10B981;--accent2:#6EE7B7;--text:#ECFDF5;--muted:#86A69D;
  --pos:#34D399;--neg:#FB7185;--warn:#FBBF24;--inset:#071A16;--gold:#FBBF24;
  --glow1:rgba(16,185,129,.13);--glow2:rgba(45,212,191,.07);
}
[data-theme="ember"]{
  --bg:#120C09;--side:#1A110D;--card:#211712;--surface:#2A1E18;--border:#3D2D24;
  --accent:#F97316;--accent2:#FDBA74;--text:#FDF6EF;--muted:#B3A096;
  --pos:#4ADE80;--neg:#FB7185;--warn:#FBBF24;--inset:#180F0B;--gold:#FDBA74;
  --glow1:rgba(249,115,22,.13);--glow2:rgba(251,191,36,.06);
}
[data-theme="daylight"]{
  --bg:#F3F4FA;--side:#EAEDF6;--card:#FFFFFF;--surface:#F6F7FC;--border:#D9DDEB;
  --accent:#6D5BD0;--accent2:#6B5DD3;--text:#1B2030;--muted:#5D6680;
  --pos:#15803D;--neg:#DC2626;--warn:#B45309;--inset:#F7F8FC;--gold:#8A6A0B;
  --glow1:rgba(109,91,208,.10);--glow2:rgba(34,211,238,.06);
}
html[data-theme="daylight"]{color-scheme:light}
html[data-theme="midnight"],html[data-theme="obsidian"],html[data-theme="aurora"],html[data-theme="ember"]{color-scheme:dark}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:radial-gradient(1000px 560px at 10% -10%,var(--glow1),transparent 62%),radial-gradient(820px 480px at 94% 0%,var(--glow2),transparent 58%),var(--bg);color:var(--text);font:14px/1.65 Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;min-height:100vh}
a{color:var(--accent2);text-underline-offset:3px}a:hover{color:var(--text)}
a:focus-visible,summary:focus-visible{outline:2px solid var(--accent2);outline-offset:3px}
::selection{background:color-mix(in srgb,var(--accent) 35%,transparent)}
.wrap{width:min(1240px,100%);margin:0 auto;padding:24px 20px 64px}
.top{display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap;padding:14px 18px;background:color-mix(in srgb,var(--card) 86%,transparent);border:1px solid var(--border);border-radius:16px;position:sticky;top:12px;z-index:10;backdrop-filter:blur(14px);box-shadow:0 14px 40px rgba(0,0,0,.16)}
.brand{display:flex;align-items:center;gap:13px}.mark{width:44px;height:44px;border-radius:50%;border:2px solid var(--gold);display:grid;place-items:center;box-shadow:0 0 24px color-mix(in srgb,var(--accent) 34%,transparent),inset 0 0 18px color-mix(in srgb,var(--accent) 30%,transparent)}
.mark span{width:19px;height:19px;border-radius:50%;background:radial-gradient(circle at 38% 32%,#fff,var(--accent) 46%,var(--accent2))}
h1{margin:0;font-size:clamp(26px,4vw,40px);line-height:1.08;letter-spacing:-.035em}
.brand h1{font-size:20px}.brand p{margin:2px 0 0;color:var(--muted);font-size:12px}
.nav{display:flex;align-items:center;gap:6px;flex-wrap:wrap}.nav a{padding:6px 10px;border:1px solid transparent;border-radius:999px;text-decoration:none;color:var(--muted);font-size:12px;font-weight:600}.nav a:hover{color:var(--text);border-color:var(--border);background:var(--surface)}
.badge,.state{display:inline-flex;align-items:center;border:1px solid var(--border);border-radius:999px;padding:3px 9px;font-size:10.5px;font-weight:800;letter-spacing:.07em;text-transform:uppercase;color:var(--muted);margin:2px;white-space:nowrap}
.badge.gold,.badge.amber{color:var(--warn);border-color:color-mix(in srgb,var(--warn) 45%,transparent)}
.badge.cyan{color:var(--accent2);border-color:color-mix(in srgb,var(--accent2) 45%,transparent)}
.badge.green{color:var(--pos);border-color:color-mix(in srgb,var(--pos) 45%,transparent)}
.badge.purple{color:var(--accent2);border-color:color-mix(in srgb,var(--accent) 50%,transparent)}
.badge.red{color:var(--neg);border-color:color-mix(in srgb,var(--neg) 45%,transparent)}
.notice{margin:18px 0;padding:12px 14px;border:1px solid color-mix(in srgb,var(--warn) 40%,transparent);background:color-mix(in srgb,var(--warn) 8%,transparent);border-radius:12px;color:var(--text);font-size:12.5px}
.hero{padding:34px 0 10px;display:grid;grid-template-columns:minmax(0,1.3fr) minmax(280px,.7fr);gap:28px;align-items:center}
.eyebrow{margin:0 0 8px;color:var(--accent2);font-size:10.5px;font-weight:800;letter-spacing:.16em;text-transform:uppercase}
.hero p.lede{font-size:16px;line-height:1.7;color:var(--muted);max-width:760px;margin:14px 0 0}
.hero-actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:22px}
.btn{display:inline-flex;align-items:center;gap:7px;border-radius:10px;padding:10px 14px;font-weight:700;font-size:12.5px;text-decoration:none;border:1px solid var(--border);color:var(--text);background:var(--card)}
.btn.primary{border-color:color-mix(in srgb,var(--accent) 55%,transparent);background:linear-gradient(135deg,var(--accent),color-mix(in srgb,var(--accent2) 72%,var(--accent)));color:#fff}
.hero-art{position:relative;min-height:270px;border-radius:20px;border:1px solid var(--border);background:linear-gradient(150deg,var(--card),var(--surface));overflow:hidden;box-shadow:0 24px 60px rgba(0,0,0,.22)}
.hero-art .orb{position:absolute;inset:0;margin:auto;width:190px;height:190px}
.orb{width:150px;height:150px;position:relative;display:grid;place-items:center}
.orb .aura{position:absolute;inset:4px;border-radius:50%;background:radial-gradient(circle at 50% 45%,color-mix(in srgb,var(--accent) 42%,transparent),color-mix(in srgb,var(--accent2) 14%,transparent) 48%,transparent 72%);filter:blur(14px)}
.orb .ring{position:absolute;inset:10px;border-radius:50%;border:1px dashed color-mix(in srgb,var(--accent2) 50%,transparent);transform:rotate(18deg)}
.orb .ring.two{inset:27px;border-style:solid;border-color:color-mix(in srgb,var(--gold) 38%,transparent);transform:rotate(-22deg)}
.orb .core{width:84px;height:84px;border-radius:50%;background:radial-gradient(circle at 38% 32%,#fff,var(--accent) 45%,var(--accent2) 82%,var(--inset));box-shadow:0 0 42px color-mix(in srgb,var(--accent) 48%,transparent)}
.orb .glint{position:absolute;width:22px;height:10px;border-radius:50%;background:rgba(255,255,255,.72);filter:blur(2px);transform:translate(-16px,-22px) rotate(-18deg)}
section{margin-top:24px;background:color-mix(in srgb,var(--card) 88%,transparent);border:1px solid var(--border);border-radius:18px;padding:22px;box-shadow:0 14px 40px rgba(0,0,0,.10)}
h2{margin:0 0 8px;font-size:18px;letter-spacing:-.01em}h3{margin:0 0 6px;font-size:11.5px;text-transform:uppercase;letter-spacing:.09em;color:var(--muted)}
.sub{margin:0 0 14px;color:var(--muted);font-size:12.5px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin-top:14px}
.card{border:1px solid var(--border);border-radius:14px;padding:14px;background:var(--surface);min-width:0}
.card p{margin:4px 0;color:var(--text);font-size:12.5px}.muted{color:var(--muted)}
.flow{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}.flow span{border:1px solid var(--border);border-radius:999px;padding:6px 10px;font-size:11.5px;background:var(--surface)}
.table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:12px;margin-top:12px}
table{width:100%;border-collapse:collapse;font-size:12.5px}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top}th{color:var(--muted);font-size:10px;text-transform:uppercase;letter-spacing:.07em}tr:last-child td{border-bottom:none}
ul{margin:8px 0 0;padding-left:18px;color:var(--text);font-size:12.5px}
.theme-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-top:14px}
.theme-card{display:flex;flex-direction:column;gap:10px;text-decoration:none;color:var(--text);border:1px solid var(--border);border-radius:16px;padding:10px;background:var(--surface);transition:transform .18s ease,border-color .18s ease}
.theme-card:hover{transform:translateY(-3px);border-color:color-mix(in srgb,var(--accent) 58%,var(--border));color:var(--text)}
.theme-window{border:1px solid var(--border);border-radius:12px;padding:10px;background:radial-gradient(300px 160px at 20% 0%,var(--glow1),transparent 70%),var(--bg);min-height:142px;display:flex;flex-direction:column;gap:8px}
.theme-window .mini-head{display:flex;gap:6px;align-items:center}.theme-window .dot{width:7px;height:7px;border-radius:50%;background:var(--accent)}
.theme-window .mini-line{height:7px;border-radius:999px;background:color-mix(in srgb,var(--accent2) 35%,var(--surface))}.theme-window .mini-line.short{width:56%}.theme-window .mini-card{border:1px solid var(--border);border-radius:8px;padding:7px;background:var(--card);display:flex;flex-direction:column;gap:5px}
.theme-card strong{font-size:13px}.theme-card small{color:var(--muted);font-size:10.5px;line-height:1.45}
.swatches{display:flex;gap:5px}.swatch{width:16px;height:16px;border-radius:50%;border:1px solid rgba(255,255,255,.18)}
.theme-hero{display:flex;justify-content:space-between;align-items:flex-end;gap:18px;flex-wrap:wrap;padding:26px 0 8px}
.theme-hero h1{font-size:clamp(28px,5vw,48px)}
.theme-links{display:flex;gap:6px;flex-wrap:wrap}
.mock{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-top:16px}
.mock-card{border:1px solid var(--border);border-radius:16px;background:var(--card);padding:16px;min-width:0}
.mock-row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:11.5px;padding:7px 0;border-bottom:1px solid color-mix(in srgb,var(--border) 70%,transparent)}.mock-row:last-child{border-bottom:none}
.bar{height:7px;border-radius:999px;background:var(--inset);overflow:hidden;margin-top:5px}.bar>span{display:block;height:100%;border-radius:999px;background:var(--pos)}.bar>span.neg{background:var(--neg)}.bar>span.warn{background:var(--warn)}
.mock-orb{width:116px;height:116px;margin:6px auto 12px}
.call{font-size:22px;font-weight:800;letter-spacing:.01em}.call.warn{color:var(--warn)}.call.pass{color:var(--pos)}
.pill-row{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}
.sample-note{margin-top:16px;border:1px solid color-mix(in srgb,var(--warn) 34%,transparent);background:color-mix(in srgb,var(--warn) 7%,transparent);border-radius:12px;padding:12px 14px;color:var(--muted);font-size:12px}
footer{margin-top:26px;border-top:1px solid var(--border);padding-top:14px;color:var(--muted);font-size:11.5px}
.wt-wrap{width:min(1240px,100%);margin:0 auto;padding:24px 20px 64px}
.wt-top{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:18px}
.wt-top a{font-weight:700;text-decoration:none}
.wt-hero{background:linear-gradient(155deg,var(--card),var(--surface));border:1px solid var(--border);border-radius:20px;padding:26px}
.wt-hero h1{margin:0 0 10px;font-size:clamp(26px,4vw,40px);letter-spacing:-.03em}
.wt-hero p{margin:8px 0;color:var(--muted);max-width:900px;line-height:1.65}
.wt-badges{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0}
.wt-group{margin-top:34px}
.wt-group h2{font-size:20px;margin:0 0 4px;letter-spacing:-.01em}
.wt-group>.muted{margin:0 0 14px}
.wt-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
.wt-card{margin:0;background:linear-gradient(155deg,var(--card),var(--surface));border:1px solid var(--border);border-radius:16px;overflow:hidden;box-shadow:0 16px 36px rgba(0,0,0,.14)}
.wt-card.wide{grid-column:1/-1}
.wt-card img{display:block;width:100%;height:auto;border-bottom:1px solid var(--border);background:var(--inset)}
.wt-card figcaption{padding:14px 16px 16px}
.wt-card strong{display:block;font-size:14px;color:var(--text);margin-bottom:5px}
.wt-card span{display:block;color:var(--muted);font-size:12px;line-height:1.6}
.wt-mobile{max-width:360px;margin:0 auto}
.wt-mobile img{border-bottom:0;border-radius:16px 16px 0 0}
.wt-note{margin-top:26px;border:1px solid color-mix(in srgb,var(--accent) 34%,transparent);background:color-mix(in srgb,var(--accent) 8%,transparent);border-radius:14px;padding:14px 16px;color:var(--text);font-size:12.5px;line-height:1.6}
@media (max-width:1050px){.theme-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.hero{grid-template-columns:1fr}.mock{grid-template-columns:1fr 1fr}}
@media (max-width:760px){.theme-grid,.mock,.wt-grid{grid-template-columns:1fr}.wrap,.wt-wrap{padding:16px 12px 40px}.top{position:static}.hero-art{min-height:220px}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important;scroll-behavior:auto!important}}
"""


def _badge(text: str, tone: str) -> str:
    return f'<span class="badge {tone}">{html.escape(text)}</span>'


def _swatches(theme: dict[str, str]) -> str:
    colors = {
        "midnight": ("#8B5CF6", "#A78BFA", "#34D399", "#0B1020"),
        "obsidian": ("#3B82F6", "#93C5FD", "#22C55E", "#090B0E"),
        "aurora": ("#10B981", "#6EE7B7", "#34D399", "#06120F"),
        "ember": ("#F97316", "#FDBA74", "#4ADE80", "#120C09"),
        "daylight": ("#6D5BD0", "#6B5DD3", "#15803D", "#F3F4FA"),
    }[theme["id"]]
    return '<span class="swatches">' + "".join(
        f'<span class="swatch" style="background:{color}"></span>' for color in colors
    ) + "</span>"


def _theme_card(theme: dict[str, str]) -> str:
    swatches = _swatches(theme)
    return f'''<a class="theme-card" data-theme="{theme["id"]}" href="./themes/{theme["id"]}/">
  <div class="theme-window" data-theme="{theme["id"]}">
    <div class="mini-head"><span class="dot"></span><span class="mini-line" style="width:42%"></span></div>
    <div class="mini-card"><span class="mini-line"></span><span class="mini-line short"></span><div class="swatches">{swatches}</div></div>
  </div>
  <strong>{html.escape(theme["name"])}</strong>
  <small>{html.escape(theme["tag"])} &middot; {html.escape(theme["note"])}</small>
</a>'''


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
    themes_html = "".join(_theme_card(theme) for theme in THEMES)
    return f"""<!doctype html>
<html lang="en" data-theme="midnight">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0B1020">
<meta name="description" content="Quantment Gold Bot: static, sanitized project preview of a quantamental XAUUSD bot. No live trading data.">
<title>Quantment Gold Bot — static project preview</title>
<style>{BASE_CSS}</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div class="brand"><div class="mark" aria-hidden="true"><span></span></div><div><h1>QUANTMENT GOLD BOT</h1><p>Quantamental XAUUSD desk &middot; static, sanitized preview</p></div></div>
  <nav class="nav" aria-label="Primary"><a href="#themes">Themes</a><a href="#project">Project</a><a href="walkthrough/">Walkthrough</a><a href="preview/">UI preview</a></nav>
</header>

<div class="notice" role="note"><strong>PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION.</strong> This static preview contains no live account data, positions, balances, P&amp;L, prices, model confidence or trade signals. It is an informational project showcase, not investment advice. The live dashboard runs only on loopback on the owner's machine.</div>

<section class="hero" aria-label="Introduction">
  <div>
    <p class="eyebrow">Gold macro decides what. Technicals decide when.</p>
    <h1>A disciplined XAUUSD desk with an honest AI boundary.</h1>
    <p class="lede">Quantment is a build-in-public quantamental gold bot: point-in-time macro fundamentals define what to consider, M15 technicals define when to act, and a deterministic rule-based overseer arbitrates. AI and research are advisory only.</p>
    <div class="hero-actions">
      <a class="btn primary" href="walkthrough/">Open the client walkthrough with screenshots</a>
      <a class="btn" href="#themes">Explore the five themes</a>
    </div>
    <div style="margin-top:14px">{_badge('STATIC PREVIEW', 'cyan')}{_badge('DEMO ONLY', 'gold')}{_badge('XAUUSD', 'purple')}{_badge('LONG ONLY', 'green')}{_badge('M15 &middot; H4', 'cyan')}</div>
  </div>
  <div class="hero-art" aria-hidden="true">
    <div class="orb"><div class="aura"></div><div class="ring"></div><div class="ring two"></div><div class="core"></div><div class="glint"></div></div>
  </div>
</section>

<section id="themes">
  <p class="eyebrow">Theme system</p>
  <h2>Five desk moods, one evidence-first layout</h2>
  <p class="sub">These samples mirror the live dashboard theme tokens. Each opens a static, illustrative theme preview with representative anatomy, recommendation evidence and status components.</p>
  <div class="theme-grid">{themes_html}</div>
</section>

<section id="project">
  <p class="eyebrow">Project</p>
  <h2>What this project is</h2>
  <p>A build-in-public implementation of a <strong>quantamental XAUUSD bot</strong>: gold macro fundamentals define <em>what</em> to consider, M15 technicals define <em>when</em> to act, and a rule-based overseer arbitrates. Exits are first-class, especially SELL decisions, and risk exits are veto-immune.</p>
  <div class="flow" aria-label="Pipeline"><span>Point-in-time macro data</span><span>Fundamental analyst</span><span>Technical analyst</span><span>Fusion</span><span>Overseer</span><span>Risk engine</span><span>Guarded demo execution</span></div>
  <p class="muted">Advisory intelligence, prediction, research and adaptive policy services are isolated, out-of-process and read-only with respect to execution.</p>
</section>

<section>
  <p class="eyebrow">Decision desk</p>
  <h2>New outlook in the application</h2>
  <div class="grid">
    <div class="card"><h3>Decision anatomy</h3><p>Scores and weighted contributions are labelled separately, so the fundamental score, technical score, combined score and blocker never look like competing values.</p></div>
    <div class="card"><h3>Prediction recommendation</h3><p>A collapsible recommendation gate exposes horizons and every mandatory evidence requirement. When evidence is insufficient, the concrete reason is shown instead of a forced call.</p></div>
    <div class="card"><h3>AI Decision Manager</h3><p>The orb is centred with its readout below the title. Decision anatomy, live macro freshness and advisory context remain clearly separated.</p></div>
    <div class="card"><h3>Learning loop</h3><p>Automatic snapshots, predictions, outcome scoring and research run read-only. Advisory AI can never originate, size, block or submit an order.</p></div>
  </div>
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
  <div class="table-wrap"><table>
    <thead><tr><th>Limit</th><th>Default</th><th>Notes</th></tr></thead>
    <tbody>
      <tr><td>Risk per trade</td><td>0.25% of equity</td><td>Base risk</td></tr>
      <tr><td>Minimum-lot risk guard</td><td>1.25% of equity</td><td>Protects against oversized minimum lots</td></tr>
      <tr><td>Bot leverage cap</td><td>5:1</td><td>Standard profile only</td></tr>
      <tr><td>Daily loss halt</td><td>1.5% of equity</td><td>Veto-immune</td></tr>
      <tr><td>Maximum drawdown</td><td>8% of equity</td><td>Flatten / halt</td></tr>
    </tbody>
  </table></div>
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
  <p><a href="./walkthrough/"><strong>Open the client walkthrough with screenshots &rarr;</strong></a> — a guided tour of the Home overview, Architecture &amp; Vitals, Decision Centre, Chart, Quant Intelligence, Predictions, Research, Policies, Performance, AI Settings, Operations and mobile experience.</p>
  <p style="margin-top:14px"><a href="./walkthrough/"><img src="./assets/screenshots/01-home-overview.jpg" alt="Quantment Home overview screenshot — sanitized synthetic demo data" loading="lazy" style="display:block;width:100%;height:auto;border:1px solid var(--border);border-radius:14px;box-shadow:0 18px 40px rgba(0,0,0,.20)"></a></p>
  <p class="muted">All screenshots use a sanitized synthetic demo fixture and masked account fields. No live account, ledger, prediction or AI data is shown.</p>
  <p><a href="./preview/">Open the static UI preview</a> — a no-JavaScript illustration of the identity, information architecture and honest state labels. It is explicitly labelled illustrative and contains no live values.</p>
  <p class="muted">Version {application} &middot; API {api} &middot; build {html.escape(build_id)} &middot; {pages_line}</p>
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
    themes_html = "".join(_theme_card(theme) for theme in THEMES[:3])
    return f"""<!doctype html>
<html lang="en" data-theme="midnight">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0B1020">
<meta name="description" content="Illustrative static UI preview for the Quantment Gold Bot. No live data.">
<title>Quantment UI preview — illustrative, no live data</title>
<style>{BASE_CSS}</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div class="brand"><div class="mark" aria-hidden="true"><span></span></div><div><h1>GOLD BOT <span style="font-size:11px;border:1px solid var(--border);border-radius:999px;padding:2px 8px;color:var(--accent2);letter-spacing:.16em">QUANTMENT</span></h1><p>AI-Enhanced Quant Intelligence &middot; static UI preview</p></div></div>
  <nav class="nav"><a href="../">&larr; Project overview</a><a href="../walkthrough/">Walkthrough</a></nav>
</header>

<div class="notice" role="note"><strong>PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION.</strong> <strong>ILLUSTRATIVE ONLY — NOT LIVE DATA.</strong> This static preview exists to show layout, identity and honest state vocabulary. It contains no prices, balances, positions, probabilities, confidence scores, hit rates or trade signals. Buttons and forms from the live dashboard are intentionally absent.</div>

<section>
  <p class="eyebrow">Identity</p>
  <h2>Manager orb &amp; palette</h2>
  <div class="grid">
    <div class="card" style="text-align:center"><div class="orb"><div class="aura"></div><div class="ring"></div><div class="ring two"></div><div class="core"></div><div class="glint"></div></div><p><span class="state">IDLE</span></p><p class="muted">The live orb reflects the deterministic managerial decision state; this static mark is decorative.</p></div>
    <div class="card"><h3>Palette system</h3><p>Midnight, Obsidian, Aurora, Ember and Daylight share one layout with theme-specific tokens.</p><p class="muted">Contrast, focus rings and reduced-motion rules are part of the live UI.</p></div>
    <div class="card"><h3>Authority markers</h3><p><span class="badge cyan">ADVISORY ONLY</span> <span class="badge gold">AI CANNOT EXECUTE</span></p><p class="muted">The deterministic engine remains the sole execution authority.</p></div>
  </div>
</section>

<section>
  <p class="eyebrow">Theme samples</p>
  <h2>Same desk, different mood</h2>
  <p class="sub">Open a theme sample to see the same decision anatomy, recommendation gate and status vocabulary in that palette.</p>
  <div class="theme-grid">{themes_html}</div>
</section>

<section>
  <h2>Quant Intelligence &mdash; honest state vocabulary</h2>
  <div class="grid">
    <div class="card"><h3>AI Intelligence</h3><p><span class="state">PENDING</span></p><p class="muted">Waiting for the first refresh. No assessment text is invented.</p></div>
    <div class="card"><h3>Predictions</h3><p><span class="state">INSUFFICIENT_DATA</span></p><p class="muted">Below the minimum resolved-sample count; raw probabilities are not presented as calibrated.</p></div>
    <div class="card"><h3>Policy Registry</h3><p><span class="state">HUMAN-GATED</span></p><p class="muted">Shadow evidence plus explicit human approval; AI actors are refused.</p></div>
    <div class="card"><h3>Research Engine</h3><p><span class="state">UNAVAILABLE</span></p><p class="muted">Shown when no reproducible as-of run exists. Small samples stay labelled.</p></div>
    <div class="card"><h3>Data Coverage</h3><p><span class="state">H1 &amp; D1 UNAVAILABLE</span></p><p class="muted">Not collected in v1. M15 execution and H4 context are the supported layers.</p></div>
    <div class="card"><h3>Services &amp; Governance</h3><p><span class="state">PENDING</span></p><p class="muted">Optional services report their own health; the dashboard never pretends they are up.</p></div>
  </div>
</section>

<section>
  <h2>Information architecture</h2>
  <ul>
    <li>State strip, account profile and mission gates</li>
    <li>Account &amp; login verification (local only)</li>
    <li>Agent steps and execution vitals</li>
    <li>Decision anatomy, centred manager orb and collapsible prediction recommendation</li>
    <li>XAUUSD candles, live positions and evidence</li>
    <li>Read-only agent terminal</li>
    <li>Quant Intelligence: AI, predictions, policies, coverage, research, services</li>
  </ul>
</section>

<footer>
  <p>Static preview &middot; build {html.escape(build_id)} &middot; no JavaScript &middot; no forms &middot; no execution controls.</p>
  <p>DEMO ONLY. Not investment advice. Live dashboard access is loopback-only.</p>
</footer>
</div>
</body>
</html>
"""


def _theme_sample(theme: dict[str, str], build_id: str) -> str:
    name = html.escape(theme["name"])
    tag = html.escape(theme["tag"])
    other_links = "".join(
        f'<a class="btn" href="../{item["id"]}/">{html.escape(item["name"])}</a>'
        for item in THEMES
        if item["id"] != theme["id"]
    )
    swatches = _swatches(theme)
    return f"""<!doctype html>
<html lang="en" data-theme="{theme["id"]}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0B1020">
<meta name="description" content="Illustrative {name} theme sample for the Quantment Gold Bot. Static preview, no live data.">
<title>Quantment theme sample — {name}</title>
<style>{BASE_CSS}</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div class="brand"><div class="mark" aria-hidden="true"><span></span></div><div><h1>QUANTMENT GOLD BOT</h1><p>Static theme sample &middot; {tag}</p></div></div>
  <nav class="nav"><a href="../../">&larr; Project overview</a><a href="../../preview/">UI preview</a><a href="../../walkthrough/">Walkthrough</a></nav>
</header>

<div class="notice" role="note"><strong>PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION.</strong> <strong>STATIC PREVIEW &middot; ILLUSTRATIVE ONLY — NOT LIVE DATA.</strong> This page shows the visual theme only. It contains no account data, prices, positions, probabilities, confidence scores or trade signals.</div>

<div class="theme-hero">
  <div><p class="eyebrow">Theme sample</p><h1>{name}</h1><p class="sub">{tag} &middot; {html.escape(theme["note"])}</p><div>{swatches}</div></div>
  <div class="theme-links">{other_links}</div>
</div>

<div class="mock">
  <section class="mock-card">
    <p class="eyebrow">Decision anatomy</p>
    <h2>Score vs contribution</h2>
    <div class="mock-row"><div><strong>Fundamentals</strong><div class="muted">score +0.42 &times; 0.60</div><div class="bar"><span style="width:42%"></span></div></div><span>+0.25 contribution</span></div>
    <div class="mock-row"><div><strong>Technicals</strong><div class="muted">score +0.61 &times; 0.40</div><div class="bar"><span style="width:61%"></span></div></div><span>+0.24 contribution</span></div>
    <div class="mock-row"><strong>Combined</strong><span class="call pass">+0.49</span></div>
    <p class="sample-note">Illustrative values only. The live anatomy shows real decision-snapshot scores, weights, contributions and blockers.</p>
  </section>

  <section class="mock-card">
    <p class="eyebrow">Prediction recommendation</p>
    <h2>Evidence gate</h2>
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap"><span class="call warn">NOT READY</span><span class="badge amber">INSUFFICIENT_DATA</span></div>
    <div class="pill-row"><span class="badge cyan">15m</span><span class="badge cyan">1h</span><span class="badge cyan">4h</span></div>
    <div class="mock-row"><span>Independent samples</span><span class="badge amber">6 / 200</span></div>
    <div class="mock-row"><span>Calibration</span><span class="badge amber">NOT FITTED</span></div>
    <div class="mock-row"><span>Cost-aware edge</span><span class="badge amber">BLOCKED</span></div>
    <p class="sample-note">No recommendation is shown until every mandatory requirement passes. Reasons are always visible.</p>
  </section>

  <section class="mock-card">
    <p class="eyebrow">Status language</p>
    <h2>Tokens &amp; state</h2>
    <div class="pill-row"><span class="badge green">PASS</span><span class="badge gold">PENDING</span><span class="badge red">FAIL</span><span class="badge cyan">ADVISORY ONLY</span><span class="badge purple">HUMAN-GATED</span></div>
    <div class="mock-row" style="margin-top:10px"><span>Positive</span><span style="color:var(--pos);font-weight:800">+0.244</span></div>
    <div class="mock-row"><span>Negative</span><span style="color:var(--neg);font-weight:800">-0.150</span></div>
    <div class="mock-row"><span>Warning</span><span style="color:var(--warn);font-weight:800">NOT READY</span></div>
    <p class="sample-note">AI is framed as advisory context and never as execution authority.</p>
  </section>
</div>

<footer>
  <p>Static, sanitized theme sample &middot; build {html.escape(build_id)} &middot; no live data &middot; no JavaScript.</p>
  <p>DEMO ONLY. Not investment advice. Risk exits remain veto-immune.</p>
</footer>
</div>
</body>
</html>
"""


def _walkthrough(build_id: str) -> str:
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
<html lang="en" data-theme="midnight">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0B1020">
<meta name="description" content="Quantment Gold Bot client walkthrough — screenshots of the trading intelligence dashboard, architecture, AI settings and mobile experience. Sanitized static preview, no live data.">
<title>Quantment Gold Bot — client walkthrough</title>
<style>{BASE_CSS}</style>
</head>
<body>
<div class="wt-wrap">
  <div class="wt-top">
    <div class="brand"><div class="mark" aria-hidden="true"><span></span></div><div><strong>QUANTMENT &middot; GOLD BOT</strong><div class="muted" style="font-size:11px">Client application walkthrough</div></div></div>
    <nav class="nav"><a href="../">&larr; Project overview</a><a href="../preview/">Static UI preview</a><a href="../#themes">Themes</a></nav>
  </div>
  <div class="wt-hero">
    <div class="wt-badges">{_badge('PUBLIC PREVIEW', 'gold')}{_badge('STATIC PREVIEW', 'cyan')}{_badge('DEMO ONLY', 'green')}{_badge('AI ADVISORY ONLY', 'purple')}</div>
    <h1>Quantment — institutional XAUUSD trading intelligence desk</h1>
    <p><strong>PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION.</strong> This walkthrough presents a sanitized static view of the premium dashboard: the deterministic trading engine, advisory AI intelligence, prediction recommendation gate, reproducible research, adaptive policy registry, AI configuration, operations and mobile PWA experience.</p>
    <p>The existing deterministic execution path is unchanged and hash-pinned. AI can never place, block, size or exit trades. Every screenshot below was captured with synthetic demo data and masked login fields.</p>
    <p class="muted">Build {html.escape(build_id)} &middot; no JavaScript &middot; no forms &middot; no live account, ledger, prediction or AI data.</p>
  </div>
  {body}
  <div class="wt-note"><strong>Authority boundary:</strong> deterministic engine owns entries, exits, sizing, SL/TP, risk limits and kill switches. AI intelligence is advisory-only and isolated from execution. This public site contains no credentials, databases, ledger rows, account identifiers or model keys.</div>
  <footer><p>Static, sanitized build &middot; <a href="../">Quantment overview</a> &middot; <a href="../preview/">Static UI preview</a> &middot; <a href="../#themes">Theme samples</a></p></footer>
</div>
</body>
</html>"""


def _not_found() -> str:
    return f"""<!doctype html>
<html lang="en" data-theme="midnight"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Not found — Quantment static preview</title><style>{BASE_CSS}</style></head>
<body><div class="wrap"><section><h2>Page not found</h2><p>This sanitized static preview has no page at that address.</p><p><a href="../">Return to the project overview</a></p><p class="muted">STATIC PREVIEW. DEMO ONLY. Not investment advice.</p></section></div></body></html>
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
    for theme in THEMES:
        _write(out_dir / "themes" / theme["id"] / "index.html", _theme_sample(theme, build_id))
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
        *[out_dir / "themes" / theme["id"] / "index.html" for theme in THEMES],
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
    parser = argparse.ArgumentParser(prog="python tools/build_public_site.py")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        result = build(Path(args.out))
    except (BuildError, VerifyError) as exc:
        print(f"build_public_site failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
