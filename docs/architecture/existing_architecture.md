# Existing Architecture (as-built)

Phase 0 reconnaissance. Everything below was read from the repository at commit `f8b272a`
(`Demo: keep order comment within MT5 30-char limit`, 2026-12-10), working tree clean,
branch `main`, remote `https://github.com/AbelShikanda/quant.git`.

Evidence labels used throughout Phase 0:

| Label | Meaning |
|---|---|
| **CONFIRMED** | Read directly from source, tests, schema, or a live probe. File/line cited. |
| **INFERRED** | Strongly implied by code paths but not executed during reconnaissance. |
| **UNVERIFIED** | Would require a live MT5 session, network, or GitHub API call to settle. |

---

## 1. What the system is

A single Python package (`goldbot`) that implements a quantamental XAUUSD strategy, a guarded
demo-execution path, a local read-only live dashboard, a static report renderer, and a local
feedback store. There is **no web framework, no Node.js, no frontend build step, and no CI**.

- **CONFIRMED** — `pyproject.toml` declares one package `goldbot` (§`[tool.setuptools.packages.find]`),
  one console script `goldbot = "goldbot.cli:main"`, Python `>=3.12,<3.13`.
- **CONFIRMED** — `.venv` runs CPython **3.12.10**. Installed: `duckdb 1.4.3`, `httpx 0.28.1`,
  `numpy 2.5.4`, `openpyxl 3.1.5`, `metatrader5 5.0.6147`, `PyYAML 6.0.3`, `pytest 9.2.0`.
  **No** pandas, pyarrow, Flask, FastAPI, uvicorn, requests.
- **CONFIRMED** — 107 tracked files; `goldbot/` holds 50 modules; 28 test modules.
- **CONFIRMED** — `pytest` baseline: **217 passed in 132.50 s**.

## 2. Process topology

```
                     ┌───────────────────────────────────────────┐
                     │  goldbot.cli agent                        │
                     │  (goldbot/agent.py:145 run_agent_loop)    │
                     │  * only MT5 client in the trading loop    │
                     │  * only writer of the execution ledger    │
                     │  * auto_execute=True by default           │
                     └───────────────┬───────────────────────────┘
                                     │ writes SQLite (WAL, single writer)
                                     ▼
                     reports/demo.execution.ledger.sqlite
                                     ▲
                                     │ mode=ro, PRAGMA query_only=ON  (never writes)
                     ┌───────────────┴───────────────────────────┐
                     │  goldbot.cli dashboard-live               │
                     │  ThreadingHTTPServer on 127.0.0.1:8010    │
                     │  (goldbot/live_dashboard.py:2274)         │
                     └───┬───────────────┬───────────────┬───────┘
                         │               │               │
        GET /  /api/state│   SSE /api/stream   POST control-plane endpoints
                         │               │               │
                         ▼               ▼               ▼
                 rendered HTML    2 s state push   subprocess.run(...)
                 (inline CSS+JS)                   goldbot.cli demo-send /
                                                   agent / kill-switch /
                                                   clear-halt / close-position /
                                                   decline / refresh-macro /
                                                   wgc-check
                         │
                         ▼
                 data/feedback/feedback.sqlite  (separate DB, only dashboard writes)
```

- **CONFIRMED** — the dashboard never imports `MetaTrader5`; a test enforces it
  (`tests/test_live_dashboard.py:706 test_no_mt5_import_in_live_dashboard`).
- **CONFIRMED** — the dashboard **does** cause MT5 activity indirectly: control-plane POSTs spawn
  guarded CLI subprocesses (`_demo_send_command` `live_dashboard.py:1496`,
  `_kill_switch_command` `:2055`, `_close_position_command` `:1550`).
- **CONFIRMED** — `/api/agent/stop` terminates the agent it spawned (module-global `_AGENT_PROCESS`,
  `live_dashboard.py:57-62`, `:2161`). The server therefore is the agent's supervisor in practice.
- **CONFIRMED** — server binds loopback only: `_validate_host` rejects anything but
  `127.0.0.1`/`localhost` (`live_dashboard.py:2968`); test at `tests/test_live_dashboard.py:547`.
- **CONFIRMED (live probe, 2026-12-15)** — dashboard listening on `127.0.0.1:8010`; agent running
  as pid 5516, `auto_execute=True`, started `2026-12-14T22:57:13Z`.

## 3. Module map (confirmed responsibilities)

| Module | Role | Key entry points |
|---|---|---|
| `cli.py` (94 KB) | All command-line surfaces; the only user-facing entry | subparsers `validate`, `hash-manifest`, `run`, `paper`, `demo-param`, `walkforward`, `demo-preflight`, `demo-send`, `agent`, `decline`, `close-position`, `calendar`, `stress`, `explain`, `sample`, `spread-report`, `tick-backtest`, `sell-review`, `trade-review`, `exec-quality`, `surprise`, `risk-correlation`, `fill-quality`, `health`, `backup`, `parquet`, `refresh-macro`, `reconnect-drill`, `wgc-check`, `reconcile`, `kill-switch`, `clear-halt`, `dashboard`, `dashboard-live` |
| `agent.py` | Guarded live loop (MT5 → strategy → ledger → optional auto-execution) | `run_agent_loop` `:145` |
| `strategy.py` | Decision orchestration | `StrategyEngine` `:46`, `SizingResult` `:35` |
| `fundamental.py` | Macro scoring/compositing | `_fundamental_components` consumer of `snapshots.fundamentals_json` |
| `technical.py` | M15/H4 indicators, ATR, triggers | `TechnicalView` producer |
| `fusion.py` | Weighted combination + entry threshold | `FusionEngine` `:16` |
| `overseer.py` | Rule-based referee (never originates) | `Overseer` `:24` |
| `exits.py` | Exit arbitration & precedence | `ExitEngine` `:25` |
| `risk_corr.py`, `contracts.py` | Risk state, typed contracts | `RiskState` `contracts.py:146` |
| `demo.py` (63 KB) | Preflight + guarded demo order submission | `run_demo_preflight` `:236`, `run_demo_order` `:1184` |
| `killswitch.py` | Flatten-and-halt | `run_kill_switch` `:332`, `halt_file_for` `:328` |
| `reconcile.py` | Broker/ledger reconciliation | module functions |
| `ledger.py` | SQLite single-writer, lock file | `Ledger` `:76` |
| `data.py` (47 KB) | MT5 feed, point-in-time macro store, DuckDB bar store, FRED/ALFRED/Treasury/GLD/GVZ/COT loaders | `MT5DataFeed` `:461`, `load_macro_directory` `:1112` |
| `backtest.py`, `walkforward.py`, `tick_backtest.py` | Historical evaluation | per-fold metrics, baselines |
| `paper.py` | Ledger-backed paper replay | no `order_send` |
| `dashboard.py` | Static self-contained HTML report renderer | `build_dashboard` `:247` |
| `live_dashboard.py` (123 KB) | Live server, state assembly, control plane | `load_state` `:474`, `LiveDashboardHandler` `:2274` |
| `live_dashboard_ui.py` (180 KB) | The entire front-end (CSS + JS + HTML as Python strings) | `_CSS` `:2271`, `_APP_JS` `:184`, `render_page` `:2780`, `render_feedback_page` `:3252` |
| `feedback.py` | Separate feedback DB + Markdown export | `create_item` `:149`, `to_markdown` `:326` |
| `health.py` | CLI health probe (ledger + optional MT5) | `run_health` `:97` |
| `econ_calendar.py` | Hard-coded 2026 Tier-1 calendar, blackout windows | `blackout_at`, `upcoming` |
| `news_stress.py`, `spread.py`, `fill_quality.py`, `surprise.py`, `trade_review.py`, `drill.py` | Diagnostics feeding dashboard vitals | — |
| `manifest.py`, `profiles.py`, `checks.py`, `validator.py`, `models.py` | Scope manifest, profile overlays, mechanical validation | `checks.py` 62 KB |
| `traceability.py`, `backup.py`, `parquet_export.py`, `buckets` | Audit/export | — |

## 4. The state payload is the de-facto front-end API

There is **one** state object. `load_state()` (`live_dashboard.py:474-933`) builds it from the
ledger, then `LiveDashboardHandler._state()` adds profile/account/notification extras
(`:2848-2895`). It is served three ways: embedded in `/` HTML, at `/api/state`, and pushed on SSE.

- **CONFIRMED (live probe)** — `/api/state` is **165,498 bytes**, **69 top-level keys**, includes
  `chart_bars` (200 bars), `position_traces`, `decisions`, `orders`, `fills`, `positions`, `logs`,
  `incidents`, `notifications`, `exec_quality`, `promotion`, `proofs`, `profile_spec`.
- **CONFIRMED** — the SSE loop pushes exactly that payload every `refresh_seconds` (default 2.0,
  `_stream_state` `:2897-2932`). Effective egress ≈ **82 KB/s per connected client**.
- **INFERRED** — this is the single biggest structural constraint on every later phase: any added
  intelligence/research payloads must not go into this stream (§22 of the brief).

Front-end is a single inline `<script>`; state arrives as `#appState[data-state]` on first paint and
then via SSE, with polling fallback when the stream fails (`connectStream`, `startPolling`,
`checkConnectionHealth` in `live_dashboard_ui.py`).

## 5. Storage

See `database_inventory.md`. Summary: SQLite ledger (single writer) + separate SQLite feedback DB +
Parquet exports + JSON runtime settings + CSV/XLSX macro inputs.

## 6. Operational entry points

- `open_dashboard.bat` → `open_dashboard.ps1` → starts `dashboard-live` on 8010 → opens browser.
- `goldbot-launch.bat` → `goldbot-launch.ps1` → menu: dashboard / preflight / demo order.
- `Gold Bot Dashboard.lnk` (repo root, **tracked in git**) → targets `open_dashboard.bat`,
  description `Open the GOLD BOT agentic dashboard`, `IconLocation ,0`.
- No Windows service, no scheduled task, no installer, no packaged executable. Launch is
  manual. **CONFIRMED.**

## 7. Honest gaps in the current architecture relative to the evolution brief

| Gap | Evidence |
|---|---|
| No version registry; version lives only in `goldbot/__init__.py:3` and `pyproject.toml:7` as `0.1.0` | CONFIRMED |
| No `/api/v1`-style versioned contract; only `{"v": 1, ...}` envelopes | CONFIRMED |
| No authentication on any endpoint (loopback + same-origin only) | CONFIRMED (`_same_origin` `:2187`) |
| Only M15 and H4 timeframes exist in the feed (`data.py:473 _TIMEFRAMES`) | CONFIRMED — no H1, no D1 |
| No AI/intelligence/research modules of any kind | CONFIRMED (package listing) |
| No PWA assets: no manifest, no service worker, no icons, no `/manifest.webmanifest` route | CONFIRMED |
| CSP is inline-only and would block a service worker (`script-src 'unsafe-inline'`) | CONFIRMED (`live_dashboard.py:50`) |
| No `.github/` directory, no workflows, no Pages config | CONFIRMED |
| `docs/contracts.md:238-240` still claims "there is no JavaScript and no external asset dependency" — stale | CONFIRMED (SSE + JS exist) |
| Feedback categories are `bug/improvement/feature/task/question` only | CONFIRMED (`feedback.py:33`) |
