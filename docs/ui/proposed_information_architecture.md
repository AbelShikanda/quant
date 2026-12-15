# Proposed Information Architecture & UI Migration Strategy

Phase 0 design output. No code has been changed. This document defines *what* replaces *what*, and the
order in which it can be done without violating the execution boundary.

---

## 1. Navigation model

Primary rail (desktop sidebar, collapsible to icon rail; mobile = bottom bar with 5 slots + "More"
sheet):

| # | Section | Route (proposed) | Replaces / absorbs |
|---|---|---|---|
| 1 | **Overview** | `/` (new default) | compact digest of Live + Intelligence + health |
| 2 | **Live Trading** | `/live` | today's entire dashboard page, minus research/intel |
| 3 | **Market Intelligence** | `/intelligence` | new |
| 4 | **Predictions** | `/predictions` | new |
| 5 | **Research Lab** | `/research` | new |
| 6 | **Adaptive Policies** | `/policies` | new |
| 7 | **Performance** | `/performance` | static report metrics + live equity |
| 8 | **AI & Models** | `/ai` | new (incl. AI Configuration, §12A) |
| 9 | **System Operations** | `/operations` | health + incidents + deployment + audit |
| 10 | **Feedback & Issues** | `/feedback` | existing page, restyled |
| 11 | **Settings** | `/settings` | account panel, profile select, AI prefs |

Hard rule: the **existing control-plane endpoints and their semantics do not move**. Routes are
additions; `/` may gain an Overview *only if* the Live page remains reachable at a stable path with
identical controls.

### Deterministic vs AI visual grammar (applies to every page)

| Layer | Border/accent | Label chip | Where it may appear |
|---|---|---|---|
| OBSERVED DATA | cyan `--cyan` | `OBSERVED` + source + timestamp | market panels |
| DETERMINISTIC | neutral panel + green/amber verdict chip | `DETERMINISTIC` + policy version | anatomy, opportunity, signals |
| AI INTERPRETATION | purple `--purple` left edge | `AI` + model id + timestamp + expiry | intelligence panels |
| PREDICTION | violet/indigo, dashed edge | `PREDICTION` + horizon + calibration state | predictions page |
| RESEARCH | purple, dashed | `RESEARCH` + experiment id | research page |

Never blend them into one number. This is the single most important visual rule in the redesign.

---

## 2. Page composition (Live Trading, evolved)

Keep the vertical rhythm the operator already knows:

1. **Global header** — brand `QUANTMENT`, version + build id, instrument chip (XAUUSD, from manifest),
   DEMO status, three service pills (Trading / Intelligence / Research), last update,
   notification centre, connection state.
2. **Control strip** — unchanged controls in unchanged order, visually separated as
   "TRADING CONTROLS" (frozen) vs "VIEW" controls (new). `AUTO EXECUTE` stays exactly where it is
   today relative to `Start Agent`.
3. **Market strip** — bid/ask/spread/session/last tick + M15/H4 context (H1/D1 only when the data
   layer actually has them; otherwise `UNAVAILABLE — not collected`).
4. **Manager** (center, preserved) — orb + decision + status, now with 9 states driven by real
   state, plus a "cycle progress" ring fed by the actual last-decision timestamp vs bar time.
5. **Tri-panel row** — Deterministic (existing anatomy + opportunity) | AI Intelligence (new) |
   Prediction (new). Same height, same typography, different accents.
6. **Chart** — M15 with H4 context marker, entry/stop/target from the *open position* only, ATR band,
   event markers from `econ_calendar`; AI scenario bands explicitly hatched and labelled as model output.
7. **Positions** — existing cards + "thesis status" (deterministic origin; AI monitoring shown as
   advisory only, never as a control).
8. **Bottom** — terminal (collapsible), recent decisions, ledger evidence.

The existing right-hand terminal column is *not* deleted; it becomes a collapsible bottom drawer so
the center column gets the width the new panels need.

---

## 3. Component system to introduce

| Token group | Proposed |
|---|---|
| Surfaces | `--bg #000`, `--surface #0a0a0a`, `--panel #111`, `--panel-2 #161616`, `--panel-3 #1b1b1b`, `--border #222`, `--border-strong #2f2f2f` |
| Text | `--text #e5e7eb`, `--muted #9ca3af`, `--faint #6b7280` |
| Accents | `--cyan #22d3ee`, `--gold #d4af37` (distinct from amber now), `--amber #fbbf24`, `--green #22c55e`, `--red #ef4444`, `--purple #a855f7`, `--violet #8b5cf6` |
| Type scale | 11 / 12 / 13 / 15 / 18 / 24 px; labels ≥11 px (current 9 px disappears) |
| Spacing | 4 / 8 / 12 / 16 / 24 / 32 |
| Radius | 6 / 10 / 14 |
| States | one primitive per state: `LOADING`, `EMPTY`, `STALE`, `UNAVAILABLE`, `NOT CONFIGURED`, `PENDING`, `NOT YET EVALUATED`, `ERROR` — each with an icon, one-line reason, and a "why" tooltip |
| Controls | fixed heights: button 32/28, input 34, toggle 28; touch targets ≥44 px on coarse pointers |

Every panel header becomes: `title · sublabel · right-aligned freshness + provenance chip`.
That single rule gives the whole app the institutional feel the brief asks for.

---

## 4. Implementation strategy for the front-end (no framework)

**Problem:** 180 KB of inline CSS/JS in f-strings cannot absorb 8 new pages. It also cannot host a
service worker (CSP `script-src 'unsafe-inline'`).

**Chosen approach — static assets + server-rendered shell, no Node, no bundler:**

1. Move `_CSS` and `_APP_JS` out of Python into `goldbot/web/` as real files
   (`app.css`, `core.js`, `pages/*.js`), versioned by content hash
   (`/static/app.<hash>.css`). Still shipped inside the Python package; no build step; `MANIFEST.in`
   or package-data entry added.
2. The server gains a `/static/<hashed-name>` route with `Cache-Control: immutable`, and the CSP
   changes from `script-src 'unsafe-inline'` to `script-src 'self'; style-src 'self' 'unsafe-inline'`
   (inline styles remain for the existing templates during migration).
3. Page shells stay server-rendered HTML (fast first paint, no JS required to read numbers).
   Per-page JS modules attach to `data-region` attributes. No global `updateState` monolith: one
   small renderer per region, driven by one SSE/poll controller.
4. The **live trading** page keeps its current rendering path until the new shell is proven
   byte-for-byte equivalent in behaviour (controls, confirm phrases, gating).

**Rejected:** SPA + bundler (adds Node to a Python-only repo, breaks "no build dependency for the
trading host"), and staying all-inline (blocks PWA and makes the UI unmaintainable).

---

## 5. Data flow for new surfaces

```
GET /api/v1/...  (new, versioned, read-only, bounded)
  ├── /system/versions      ← config/version.yaml + git commit
  ├── /system/services      ← health files written by each optional service
  ├── /market/snapshot      ← snapshot provider (own process), cached row
  ├── /predictions?...      ← intelligence DB, immutable history
  ├── /research/summary     ← research DB
  ├── /policies/active      ← policy registry
  └── /models/status        ← gateway health cache
```

Rules:
- Trading state keeps using the **existing** `/api/state` + `/api/stream` unchanged.
- New channels are separate, low-frequency, and individually cacheable.
- Every field carries `source`, `observed_at`, `retrieved_at`, `freshness`, `schema_version`.
- A missing service yields `{"status":"unavailable","reason":...}` — never an empty success.

---

## 6. Migration sequence (maps to implementation phases 8–9)

| Step | Work | Gate |
|---|---|---|
| M0 | Freeze evidence: hash table + behaviour tests from `risk_boundary_map.md` | hashes match |
| M1 | Extract CSS/JS to static assets; add `/static` route; extend CSP; keep page identical | visual diff = none, all tests green |
| M2 | Introduce design tokens + panel/state primitives; restyle existing page only | no control changes |
| M3 | Add shell navigation + `/live` alias; `/` becomes Overview | Live page still reachable, controls identical |
| M4 | Add header version/service pills (reads `/api/v1/system/*`) | shows `UNAVAILABLE` until services exist |
| M5 | Add Intelligence / Predictions / Research / Policies / AI / Operations pages as **empty-state-first** surfaces | each renders honest `NOT CONFIGURED` before backends land |
| M6 | Wire each page to its real endpoint as the corresponding backend phase completes | no fabricated values at any point |
| M7 | Mobile layouts + PWA shell | install + offline shell verified |
| M8 | 3D orb upgrade (9 states, cycle progress) driven only by real state | reduced-motion honoured |

**Anti-goal:** building all 11 pages against mock data first. The brief explicitly forbids
fabricated confidence/activity; empty-state-first is the discipline that enforces it.

---

## 7. Mobile information architecture (deliberate, not shrunken)

Bottom bar: `Overview · Live · Intelligence · Positions · More`.

First screen on a phone shows, in order: decision state (large), risk state, bid/ask + spread,
open positions, AI availability pill, last update, connection state. The orb shrinks to a 96 px
status indicator. Terminal, gate detail, evidence, and the full chart live behind drill-downs.
Tables become definition-list cards; nothing scrolls horizontally.

---

## 8. Icon / identity

Replace the CSS gradient square with a real SVG mark: an angular gold ingot silhouette whose top face
is a candlestick/step structure and whose edge encodes a probability distribution — no robots, no
circuit boards. Deliver as `icon.svg` + PNG renders 192/512/maskable + `.ico`, plus the same asset
used by the Windows shortcut and the PWA manifest.

---

## 9. Identity correction (evidence-based)

The brief states the desktop shortcut currently shows "Marketing Bot". **That is inaccurate for this
repository.** Reconnaissance found:

- `Gold Bot Dashboard.lnk` (repo root, tracked in git) → `open_dashboard.bat`, description
  *"Open the GOLD BOT agentic dashboard"*, `IconLocation ,0` (generic blank icon).
- The `Marketing Bot.lnk` on this user's Desktop targets
  `C:\WINDOWS\system32\wscript.exe "…\Desktop\projects\marketing\launch-hidden.vbs"` — an **unrelated
  WhatsApp marketing project**, not Quantment.

So the required work is: rename the shortcut to **Quantment**, give it the new icon, update the
launcher console strings (`GoldBot launcher`, `Starting GOLD BOT dashboard`), the window title
(`Gold Bot - Agentic Desk`), the brand in `render_page`, and the PWA manifest name/short_name —
while leaving Python module names (`goldbot`) untouched as instructed. The Marketing Bot shortcut is
outside this repo and must not be touched.
