# Dependency Map

Phase 0 reconnaissance — verified against `goldbot/` at commit `f8b272a`.

## 1. External dependencies (declared vs installed)

| Package | Declared (`pyproject.toml`) | Installed in `.venv` | Used by | Notes |
|---|---|---|---|---|
| `PyYAML` | `6.0.3` | 6.0.3 | manifest/profile loading | pure |
| `httpx` | `0.28.1` | 0.28.1 | data refresh / validation network probes | only network egress |
| `openpyxl` | `3.1.5` | 3.1.5 | `GLD.xlsx`, WGC XLSX | |
| `MetaTrader5` | `5.0.6147` | 5.0.6147 | `data.MT5DataFeed`, `demo`, `killswitch`, `checks`, `health` | **Windows-only, live terminal required** |
| `python-dateutil` | `4.0.0` | present | date parsing | |
| `duckdb` | `1.4.3` | 1.4.3 | `DuckDBBarStore`, Parquet analytics | |
| `numpy` | `2.5.4` | 2.5.4 | numeric helpers | |
| `pytest` | `9.2.0` (dev) | 9.2.0 | tests | |

**Deliberately absent** (CONFIRMED): Flask, FastAPI, uvicorn, starlette, pandas, pyarrow, requests,
jinja2, any LLM SDK, any Node/npm toolchain, any ORM/alembic, any Redis/Kafka/Docker.

**Implication for Phase 1+:** the intelligence/research services must either stay stdlib-only or add
a pinned dependency with justification. The current stack can serve JSON, run DuckDB analytics, and
call HTTP APIs without new packages.

## 2. Intra-package dependency graph (imports, confirmed by reading modules)

```
contracts.py ──(types only, no goldbot imports)──► everything
    ▲
    ├── data.py  ──► contracts
    ├── fundamental.py ──► contracts, data(PointInTimeStore)
    ├── technical.py ──► contracts, indicators
    ├── indicators.py ──► contracts
    ├── fusion.py ──► contracts
    ├── overseer.py ──► contracts
    ├── exits.py ──► contracts
    ├── strategy.py ──► contracts, fundamental, technical, fusion, overseer, exits
    ├── ledger.py ──► contracts (+ sqlite3, file lock)
    ├── demo.py ──► contracts, data, strategy, ledger, manifest, verdict helpers
    ├── agent.py ──► data, strategy, ledger, demo(run_demo_order), refresh, econ_calendar
    ├── killswitch.py ──► data, ledger, demo-ish helpers
    ├── paper.py ──► strategy, ledger, contracts
    ├── backtest.py / walkforward.py / tick_backtest.py ──► strategy, data
    ├── dashboard.py ──► nothing (pure renderer, stdlib only)
    ├── feedback.py ──► nothing (sqlite3 + stdlib)
    ├── account_settings.py ──► nothing (json + stdlib)
    ├── live_dashboard.py ──► account_settings, feedback, live_dashboard_ui, profiles,
    │                         econ_calendar, spread, news_stress (lazy), manifest helpers
    ├── live_dashboard_ui.py ──► nothing (string templates only)
    ├── health.py ──► contracts (+ lazy `data.MT5DataFeed`)
    └── cli.py ──► every module above
```

### Hard boundaries that already exist (must be preserved)

| Boundary | Enforcement | Evidence |
|---|---|---|
| Dashboard/UI must not import MT5 | test | `tests/test_live_dashboard.py:706` |
| Dashboard must not write the trading ledger | `mode=ro` + `PRAGMA query_only=ON` per request; test | `live_dashboard.py:118-125`, `tests/test_live_dashboard.py:370` |
| Feedback must not touch the ledger | separate DB path constant | `feedback.py:29-31` |
| Static renderer must not import MT5 | module docstring + no imports | `dashboard.py:1-14` |
| Single writer | `Ledger` + `.writer.lock` | `ledger.py:76`, `recon` tests |
| Loopback-only server | `_validate_host` | `live_dashboard.py:2968` |
| Same-origin POST | `_same_origin` | `live_dashboard.py:2187`, test `:747` |

**Nothing currently enforces "UI must not create an alternate execution pathway"** other than the
fact that every write action is a `subprocess.run` of a guarded CLI verb. That is a behavioural
convention, not a test. Phase 1 should add an explicit test.

## 3. Dependency layers by criticality

| Layer | Modules | May an AI/research service import it? |
|---|---|---|
| **A. Trading-critical (frozen)** | `contracts`, `strategy`, `fusion`, `overseer`, `exits`, `risk_corr`, `technical`, `fundamental`, `data`, `ledger`, `demo`, `agent`, `killswitch`, `reconcile`, `manifest`, `profiles` | **No.** Read-only consumers at most; no edits. |
| **B. Evaluation (offline)** | `backtest`, `walkforward`, `tick_backtest`, `paper`, `baselines`, `checks`, `validator` | Read/import allowed; must not be mutated by research workers. |
| **C. Presentation** | `live_dashboard`, `live_dashboard_ui`, `dashboard`, `feedback`, `account_settings`, `health` | Read-only; UI may consume new services. |
| **D. Diagnostics** | `spread`, `news_stress`, `fill_quality`, `surprise`, `trade_review`, `sell_review`, `risk_corr`, `traceability`, `parquet_export`, `backup`, `drill`, `econ_calendar`, `wgc`, `freshness` | Safe to extend. |
| **E. New (Phase 1+)** | `quantment_intelligence/`, `quantment_research/`, `quantment_gateway/` | Must depend **only** on B/C/D + contracts, never on A, and never write the ledger. |

## 4. UI → data dependency (the real coupling)

The front-end has no data layer of its own. Every number on screen originates from the single
`load_state()` payload. The only front-end-side computations are:

- orb animation/decision wording (`live_dashboard_ui.py` `updateState` ~`:1011`)
- formatting helpers (`fmtSigned`, `fmtUtcClock`, `fmtTraceTime`)
- chart drawing from `chart_bars` (`drawChart` `:1273`)
- notification rendering (`renderNotifications` `:309`)
- SSE/poll fallback state machine (`connectStream` `:1916`, `startPolling` `:1891`)

**CONFIRMED:** there is no client-side fetch of anything except `/api/state`, `/api/agent/status`,
`/api/stream`, and the feedback endpoints. A new AI/prediction surface therefore needs new
endpoints; it cannot be faked client-side, and it must not be crammed into `load_state()`.

## 5. Risk of coupling (ranked)

| # | Risk | Why | Mitigation direction |
|---|---|---|---|
| 1 | `load_state()` is a 460-line god-function and the only data contract | Any new surface tempts edits here, which sits next to the control plane in the same file as the execution-spawning code | Keep it untouched; add separate read-only providers and separate endpoints |
| 2 | `live_dashboard_ui.py` (180 KB of inline CSS/JS/HTML) has no build step and no module boundaries | UI evolution at the required scale is not maintainable in one f-string | Introduce static assets served by the existing server, or a generated bundle; keep the server stdlib |
| 3 | `demo.py` (63 KB) mixes preflight, override path, and submission | Highest-consequence file in the repo | Treat as frozen; verify by test, never edit |
| 4 | `data.MT5DataFeed` supports only M15/H4 | Brief asks for H1 and D1 context | Add a *read-only* multi-timeframe snapshot provider; do not change the execution feed |
| 5 | 165 KB SSE frame every 2 s | Mobile/PWA budget, and any added payload | New bounded endpoints + separate low-frequency channels |
| 6 | Everything is one process tree under the user's Windows session | A crashed research worker must not take down the agent | Run optional services as separate processes with timeouts and health files |
