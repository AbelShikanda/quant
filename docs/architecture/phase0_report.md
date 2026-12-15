# Phase 0 Report — Reconnaissance Gate

**Status: PHASE 0 COMPLETE — awaiting human review. Phase 1 has not started.**
**No source file was modified.** The only changes in the working tree are new files under `docs/`.

| Field | Value |
|---|---|
| Repository | `https://github.com/AbelShikanda/quant.git` |
| Branch / HEAD | `main` / `f8b272a` (*Demo: keep order comment within MT5 30-char limit*, 2026-12-10) |
| Source tree | clean before Phase 0; only untracked `docs/` additions after |
| Python | CPython 3.12.10 in `.venv` |
| Test baseline | **217 passed in 132.50 s** |
| Instrument scope | XAUUSD spot, long-only, M15 execution, H4 context |
| Live probe | `127.0.0.1:8010` reachable; agent pid 5516, `auto_execute=True`, started `2026-12-14T22:57:13Z` |

### Documents produced

| Document | Purpose |
|---|---|
| `docs/architecture/existing_architecture.md` | as-built topology, module map, payload anatomy |
| `docs/architecture/dependency_map.md` | external + internal dependency graph, boundaries, coupling risk |
| `docs/architecture/integration_map.md` | endpoint table, subprocess command lines, metric provenance |
| `docs/architecture/risk_boundary_map.md` | frozen surface + SHA-256 baselines + per-phase verification |
| `docs/architecture/database_inventory.md` | 13 tables, live row counts, stores, what may not be disturbed |
| `docs/architecture/implementation_plan.md` | phases 0–11, deliverables, gates, §27 template |
| `docs/ui/current_ui_inventory.md` | what the front-end is, measured |
| `docs/ui/proposed_information_architecture.md` | target IA, design system, migration M0–M8 |
| `docs/deployment/pwa_architecture.md` | PWA feasibility, CSP work, HTTPS requirement |
| `docs/deployment/github_pages_architecture.md` | static preview build, verification, limitations |
| `docs/versioning/versioning_strategy.md` | version registry, compatibility rules, rollout |
| `docs/architecture/phase0_report.md` | this gate report |

Evidence labels used below: **CONFIRMED** (read from source/tests/schema/live probe),
**INFERRED** (implied by code paths, not executed), **UNVERIFIED** (needs a live MT5 session,
network, or GitHub API).

---

## 1. Existing functionality

A single Python package, `goldbot` (50 modules), with no web framework, no Node, no frontend build,
and no CI. One CLI (`goldbot.cli`) exposes 30+ subcommands. The trading loop is `agent.py::run_agent_loop`:
MT5 feed → `strategy.decide` → ledger decision row → optional guarded demo order send. **CONFIRMED.**

The deterministic core is complete and tested:

| Layer | Module | What it does |
|---|---|---|
| Fundamentals | `fundamental.py` | real yields, USD, ETF, COT, central-bank inputs from free CSV/XLSX |
| Technicals | `technical.py` | M15/H4 indicators, ATR, triggers |
| Fusion | `fusion.py` | weighted combination + entry threshold |
| Arbitration | `overseer.py` | rule-based referee, never originates |
| Exits | `exits.py` | exit arbitration + precedence, risk exits veto-immune |
| Execution | `demo.py` | preflight, override path, `order_send` |
| Ledger | `ledger.py` | SQLite, WAL, single writer, lock file |
| Kill switch | `killswitch.py` | flatten-and-halt |
| Evaluation | `backtest.py`, `walkforward.py`, `tick_backtest.py`, `paper.py` | historical + paper replay |

**What does not exist:** any AI, intelligence, prediction, research, or policy component. Any
authentication. Any PWA asset. Any version registry. Any CI. **CONFIRMED** by package listing,
`pyproject.toml`, and the absence of `.github/`.

---

## 2. UI surfaces

Three distinct surfaces exist and all three must survive:

| # | Surface | Entry | Storage | Constraint |
|---|---|---|---|---|
| 1 | Live dashboard | `goldbot.cli dashboard-live` → `127.0.0.1:8010` | reads ledger `mode=ro`; writes only `data/feedback/feedback.sqlite` | never imports MT5 (enforced by test) |
| 2 | Feedback page | `/feedback` on the same server | separate SQLite | 41 rows today |
| 3 | Static report | `goldbot.cli dashboard` → `goldbot/dashboard.py::build_dashboard` | self-contained HTML | no server, no JS required |

**CONFIRMED.** The live UI is 180,671 bytes of CSS + JS + HTML living entirely inside
`goldbot/live_dashboard_ui.py` (inline f-strings), served under a CSP of
`default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'`
(`live_dashboard.py:50`).

**The de-facto front-end API is one object.** `load_state()` (`live_dashboard.py:474-933`) produces a
payload that is **165,498 bytes across 69 top-level keys**, including 200 `chart_bars`. It is embedded in
`/` HTML, served at `/api/state`, and pushed over SSE every 2 s — **≈82 KB/s per connected client**
(live probe, 2026-12-15). This is the single biggest structural constraint on every later phase.

`/favicon.ico` returns **204 No Content** (no icon exists).

---

## 3. Data contracts

- **Trading ledger** (SQLite, 13 tables, 13.0 MB): `snapshots 775`, `decisions 775`,
  `strategy_decisions 775`, `strategy_runs 56`, `positions 5`, `orders 1`, `fills 1`, `logs 315`,
  `incidents 4`, `chart_bars 2273`. Schema source: `config/storage.schema.sql`. **No migration
  versioning exists.**
- **Feedback DB** (separate file): 41 rows, categories `bug/improvement/feature/task/question`.
- **Analytical layer:** Parquet exports + DuckDB 1.4.3 for OHLCV; JSON runtime settings; CSV/XLSX macro
  inputs in `data/raw/macro/` (DFII10, T10YIE, DTWEXBGS, ALFRED vintage, COT zips, GLD.xlsx, GVZ,
  Treasury real yield).
- **Contracts:** `goldbot/contracts.py` holds `StrategyDecision`, `ExitDecision`, `RiskState` etc. No
  version field, no `schema_version`, no point-in-time `observed_at` on the emitted decision row beyond
  timestamps already stored.

**Honest gap:** there is no snapshot artefact separate from the 165 KB state object. Anything new that
needs "the inputs the strategy saw" currently has to re-read the ledger or recompute — which the brief
forbids for analytics. Phase 2 exists to fix exactly this.

---

## 4. Execution boundary

One authoritative path, and nothing new may join it. **CONFIRMED** from `agent.py`:

```
closed M15 bar
  └─ run_agent_loop (:278)
       ├─ blockers: stop file, kill-switch halt, max_iterations
       ├─ strategy.decide → StrategyDecision
       ├─ ledger.record_decision
       └─ if auto_execute and decision == "ENTER_LONG" (:384)
            ├─ skip if position open / halt appeared / daily or drawdown halt
            └─ demo.run_demo_order(..., send=True, authorization_mode="standing")
                 └─ full preflight → order_send
```

Exits are separate: broker-side SL/TP at submission, plus engine-side `ExitEngine` arbitration where
risk exits are veto-immune.

Demo-only guards, all live: account `trade_mode != 0` → exit 2; expected-login mismatch → exit 2;
terminal algo trading off → exit 2; Python trade API disabled → exit 2; `real_money_allowed: false` in
the manifest; phrase gates (`SEND DEMO ORDER`, `FLATTEN AND HALT`, `RESUME TRADING`, `END TRADE`,
`SHUT DASHBOARD`).

**Frozen surface (SHA-256 recorded in `risk_boundary_map.md` §1):** `agent.py`, `demo.py`, `exits.py`,
`killswitch.py`, `strategy.py`, `fusion.py`, `overseer.py`, `risk_corr.py`, `ledger.py`, `data.py`,
`contracts.py`, `reconcile.py`, `manifest.py`, `config/scope.gold.v1.yaml`, and the profile YAMLs.

Two residual risks that are pre-existing and must be documented, not silently "fixed":

1. `POST /api/agent/start` defaults `auto_execute` to **true** (`live_dashboard.py:2414`). Any new UI
   control must send an explicit value.
2. `POST /api/agent/execute` validates only the phrase `SEND DEMO ORDER`; there is no server-side
   "preflight PASS" precondition. `Accept & Execute` gating is client-side plus the phrase check.

---

## 5. Database inventory

| Store | Size | Writer | Notes |
|---|---|---|---|
| `reports/demo.execution.ledger.sqlite` | 13,004,800 B | agent only | 13 tables, WAL, lock file |
| `data/feedback/feedback.sqlite` | small | dashboard only | 41 rows |
| Parquet/DuckDB bars | — | `data.py` | analytical only |
| JSON settings | — | dashboard/CLI | non-trading |

Read-only discipline is enforced by a test: `test_read_only_state_does_not_change_ledger_bytes`.
No PostgreSQL, correctly. No migration table — Phase 1 adds one for **new** databases only; historical
ledger rows stay as written.

---

## 6. Dependencies

Declared in `pyproject.toml`, installed in `.venv`: `numpy 2.5.4`, `httpx 0.28.1`, `openpyxl 3.1.5`,
`metatrader5 5.0.6147`, `PyYAML 6.0.3`, `duckdb 1.4.3`, `pytest 9.2.0` (Python 3.12.10).
**No pandas, pyarrow, Flask, FastAPI, uvicorn, requests, Node.**

Consequence: the intelligence service must be stdlib (`http.server` / `urllib`) or depend on `httpx`
only. Import boundaries are enforceable by AST scan and are specified in `risk_boundary_map.md` §4.

---

## 7. Visual system (as it exists)

The palette the brief asks to keep is already there — and one collision:

```css
--bg:#000; --surface:#0a0a0a; --panel:#111; --panel2:#161616; --border:#222;
--text:#e5e7eb; --muted:#9ca3af;
--cyan:#22d3ee; --amber:#fbbf24; --green:#22c55e; --red:#ef4444;
--purple:#a855f7; --gold:#fbbf24;   /* gold == amber */
```

| Aspect | Reality |
|---|---|
| Font scale | labels heavily **9–11 px** (`.gate-metrics dt` 9 px, `.vitals-group` 9 px) — the real readability defect |
| Spacing / radius | no scales; 2–18 px and 4–14 px chosen per rule |
| Buttons | 8 variants, no shared min-height |
| States | empty/loading/error exist but inconsistently (`.muted`, `—`, `WAITING FOR BARS`); no shared `STALE/UNAVAILABLE/NOT CONFIGURED` primitive |
| Orb | inline SVG, sonar rings, pointer tilt, spin duration/direction driven by real decision score — **good foundation** |
| Orb states | **4** (`enter/notrade/halt/idle`), brief asks for 9; status text is binary `THINKING`/`IDLE` |
| Motion | `prefers-reduced-motion` honoured in 4 blocks + a JS flag |
| Accessibility | `lang`, viewport, native `<dialog>`, `aria-live` present; no `<nav>`, no skip link, no form `for`/`id` binding, partial `:focus-visible` |
| Identity | CSS gradient square `.logo`; window title `Gold Bot - Agentic Desk`; no SVG mark |

---

## 8. Responsive behaviour

Three breakpoints: **1180 px**, **1100 px**, **760 px** (plus one at 2776 for the feedback grid).

| Width | Behaviour |
|---|---|
| >1180 | 3-column layout |
| 1100–1180 | top panels stack, layout still 3 columns |
| ≤1100 | layout → 1 column, node grid → 2 |
| ≤760 | account form and profile body → 1 column |

**This is shrink-to-fit desktop, not a mobile design.** At 390 px: header becomes a tall control block,
vitals become a long list, the terminal `<pre>` eats a screen, the 230 px orb dominates. No bottom
navigation, no drawer, no table→card conversion, no 44 px touch targets.

---

## 9. Missing capabilities (measured, not guessed)

| Brief requirement | Current reality |
|---|---|
| Version + build id in header | none anywhere; version exists only as `0.1.0` in two files |
| `/api/v1` versioned contracts | none; only `{"v":1,...}` envelopes |
| Market snapshot artefact | none — one 165 KB state object |
| Intelligence / prediction / research / policy | none |
| H1 / D1 context | **do not exist in the data layer** (`data.py:473` has only `M15`, `H4`) |
| Navigation across 11 sections | none — single page |
| Semantic state primitives | none |
| PWA manifest / service worker / icons | none; `/favicon.ico` = 204 |
| Authentication | **none** — loopback bind + same-origin check only |
| CI / Pages | none — no `.github/` |
| Feedback categories for AI/UI/PWA/versioning | none |

---

## 10. Integration risks (ranked)

| # | Risk | Class | Mitigation in plan |
|---|---|---|---|
| 1 | New AI surface quietly becomes an approval gate for entries | Design | I2 import guards + no call site in `agent.py` |
| 2 | The 165 KB / 2 s state stream is reused for new data, multiplying egress | Performance | separate low-frequency `/api/v1/*` channels (Phases 2–7) |
| 3 | `auto_execute` defaults true; a new start control omits the flag | Execution | explicit value required; test in Phase 8 |
| 4 | A policy engine touches risk keys | Execution | protected-key denylist at load and write (Phase 5) |
| 5 | Service worker caches `/api/state` (account login, PnL) | Privacy | network-only denylist + source assertion (Phase 9) |
| 6 | CSP blocks the service worker | PWA | CSP tightened in Phase 8/9, verified in console |
| 7 | Static Pages build leaks ledger/env/local paths | Privacy | allowlist + verifier that fails the build (Phase 10) |
| 8 | Research re-implements the backtest and drifts from live logic | Correctness | research imports existing `backtest`/`walkforward` only |
| 9 | Dashboard restart orphans a child agent that keeps writing | Ops | INFERRED, pre-existing; must be documented, not "fixed" inside a feature phase |
| 10 | H1/D1 requirements get faked with resampled M15 | Honesty | `UNAVAILABLE` until real collection exists |
| 11 | AI output is parsed into a trade decision | Execution | advisory text only; schema has no execution field |
| 12 | Scope change applied without re-calibration | Correctness | supervisor-only apply + versioned scope dimension (Phase 5/7) |

---

## 11. Implementation order

Phases 0–11 as specified in `implementation_plan.md` §2:

```
0 recon → 1 foundation (version, /api/v1, schemas, guards)
        → 2 snapshot provider
        → 3 intelligence ─┐
        → 4 prediction  ──┼→ 5 policy registry
        → 6 research ─────┴→ 7 governance
        → 8 UI → 9 PWA → 10 Pages → 11 hardening
```

Why this order and not "UI first": the brief makes correctness and completeness of information the top
priority, and the UI must never render mock data. Pages built before their contracts would have to be
built twice or filled with fiction. The exception is deliberate: Phase 8 creates every new page
empty-state-first, so the shell exists before the backends land.

---

## 12. UI migration strategy

Chosen: **static assets + server-rendered shell, no Node, no bundler.**

1. Extract `_CSS` / `_APP_JS` into `goldbot/web/` real files with content-hashed URLs, served by the
   existing `ThreadingHTTPServer`.
2. Keep server-rendered HTML so numbers are readable with JS disabled and first paint is fast.
3. One small renderer per `data-region` + one SSE/poll controller, replacing the `updateState` monolith.
4. The Live page keeps its current rendering path until byte-equivalent behaviour is proven.
5. Controls, confirm phrases, and payloads are frozen; `/live` alias added; `/` may become Overview
   only if Live stays reachable with identical controls.

**Rejected:** SPA + bundler (adds Node to a Python-only trading host; breaks the "no build dependency"
constraint) and staying all-inline (blocks PWA, and 180 KB of f-strings cannot absorb eight new pages).

Migration slices M0–M8 are in `proposed_information_architecture.md` §6; each slice has a gate.

---

## 13. PWA feasibility

**Feasible on desktop today, feasible on phone only with a trusted local certificate.**

| Requirement | Status |
|---|---|
| Manifest + icons | not present; straightforward |
| Service worker | **blocked by current CSP** (`script-src 'unsafe-inline'`) — must tighten to `script-src 'self'` |
| Secure context | `127.0.0.1` counts as secure on desktop |
| Phone over LAN | plain HTTP is not a secure context; install requires a local CA + HTTPS reverse proxy |
| Sensitive data | `/api/state` carries account login and PnL — **must never be cached** |
| Public tunnel | rejected: exposes the trading dashboard, which has no auth |

Auth must exist before any LAN/LAN-like exposure. That is a security prerequisite, not a PWA feature.

---

## 14. GitHub Pages limitations

| Limitation | Consequence |
|---|---|
| Pages is static only | cannot host the dashboard, intelligence, research, or any control endpoint |
| Project pages live on a sub-path | absolute `/static` and `/api` URLs break; build must rewrite |
| Public content is permanent | sanitisation happens **before** upload; anything committed is public |
| Repo visibility / plan determines availability | **UNVERIFIED** — no GitHub API call was made in Phase 0 |
| Published site can be mistaken for the live app | header must read `PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION` |
| No secrets may be build inputs | deployment token, if used, stays a runtime secret of the local app |

Recommended deployment: Actions-artifact deploy with `actions/upload-pages-artifact` +
`deploy-pages`, not a `gh-pages` branch. Build script is stdlib Python; no Node.

---

## 15. §27 completion report — Phase 0

| # | Item | Result |
|---|---|---|
| 1 | **Objective** | Establish the factual as-built baseline and a gated plan before any change. |
| 2 | **Scope delivered** | Repo reconnaissance, 12 documents, frozen-hash baseline, live probe. No implementation. |
| 3 | **Files created** | The 12 documents listed at the top of this report. |
| 4 | **Files modified** | **None.** `git status` shows only untracked `docs/` directories. |
| 5 | **Frozen surface** | SHA-256 baseline computed for all 15 frozen files, recorded in `risk_boundary_map.md` §1. No file edited. |
| 6 | **Architectural decisions** | (a) docs-only Phase 0; (b) static-assets-over-bundler for the UI; (c) Actions-artifact Pages deploy; (d) application version 0.2.0, not 1.0.0; (e) new data goes on low-frequency `/api/v1` channels, never the 2 s state stream; (f) PWA phone install requires local CA — no public tunnel. |
| 7 | **Database changes** | **None.** Live row counts recorded: ledger 13,004,800 B / 13 tables; feedback 41 rows. |
| 8 | **API changes** | **None.** Existing endpoint table and exact subprocess command lines documented. |
| 9 | **UI changes** | **None.** Current layout, palette, breakpoints, orb states, and JS inventory documented. |
| 10 | **Version changes** | **None applied.** Recommendation recorded: `0.1.0 → 0.2.0` at Phase 1, with `config/version.yaml` as single source of truth. |
| 11 | **Tests executed** | `pytest` → **217 passed in 132.50 s**, no skips, no deselections. |
| 12 | **Execution-boundary verification** | Read-only review of `agent.py`, `demo.py`, `exits.py`, `killswitch.py`; single-path call graph traced; demo-only guards enumerated; phrase gates located by line. Hashes recorded for future diffs. |
| 13 | **AI-independence verification** | Trivially true today (no AI exists). The Phase 1 harness is specified to keep it true: AI-off decision equality + import scan. |
| 14 | **Security review** | Loopback-only bind (tested); same-origin check; **no authentication anywhere**; CSP inline-only; sensitive `account_login`/PnL in state; `/api/agent/execute` has no server-side preflight precondition; `auto_execute` defaults true. All documented as pre-existing, none changed. |
| 15 | **Performance impact** | No change (nothing shipped). Baseline measured: `/api/state` 165,498 B / 69 keys / 200 bars; SSE ≈82 KB/s per client; startup state build is the dominant dashboard cost. |
| 16 | **Honesty statement** | **UNVERIFIED:** GitHub repo visibility, Pages entitlement, `gh` auth, live MT5 behaviour during Phase 0. **INFERRED:** dashboard-restart orphans child agent. **HUMAN_JUDGMENT:** whether 0.2.0 vs 1.0.0, whether PWA-on-phone is worth the CA work, whether the state payload should be split before Phase 8. **BLOCKED:** none for Phase 0. |
| 17 | **Remaining tasks + gate** | Phase 1 begins only after human approval of this document set. First Phase 1 deliverable is `config/version.yaml` + the frozen-hash test. |

---

## 16. Advance gate

| Gate item | Result | Evidence |
|---|---|---|
| Existing functionality documented | **PASS** | `existing_architecture.md`, module map with line anchors |
| All three UI surfaces documented and preserved in plan | **PASS** | `current_ui_inventory.md` §1; `implementation_plan.md` §11 |
| Data contracts documented | **PASS** | `database_inventory.md`, `integration_map.md` §4 |
| Execution boundary provable | **PASS** | `risk_boundary_map.md` §1–§2, hash table |
| DB inventory + counts | **PASS** | 13 tables, 13.0 MB, live counts |
| Dependency map | **PASS** | `dependency_map.md` |
| Visual system documented | **PASS** | `current_ui_inventory.md` §3 |
| Responsive behaviour documented honestly | **PASS** | `current_ui_inventory.md` §4 |
| Missing capabilities enumerated | **PASS** | `current_ui_inventory.md` §8, this report §9 |
| Integration risks ranked | **PASS** | this report §10 |
| Implementation order defined | **PASS** | `implementation_plan.md` §2 |
| UI migration strategy defined | **PASS** | `proposed_information_architecture.md` §6 |
| PWA feasibility assessed | **PASS** | `pwa_architecture.md` |
| Pages limitations stated | **PASS** | `github_pages_architecture.md` §7 |
| Tests run, baseline recorded | **PASS** | 217 passed / 132.50 s |
| No source modified | **PASS** | `git status` |
| Human review of Phase 0 | **PENDING** | this document |

---

## 17. Items that need an owner decision before Phase 1

1. **Version bump:** `0.2.0` (recommended, honest) vs `1.0.0` (declares existing contracts stable).
2. **State payload split:** do we introduce `/api/v1/market/snapshot` *before* touching the UI
   (recommended), or keep one payload until Phase 8?
3. **PWA on phone:** accept the local-CA + HTTPS-proxy work, or ship desktop-only PWA and treat phone
   as responsive-web only?
4. **`auto_execute` default:** leave the pre-existing server default `true` untouched (documented) or
   require an explicit value server-side? Changing it modifies dashboard behaviour and needs approval.
5. **`/api/agent/execute` preflight precondition:** leave as-is (client gate + phrase) or add a
   server-side preflight check? Out of original scope; needs explicit approval either way.

## 18. Observations worth attention (not Phase 0 blockers)

- `state.stale = true` in the live probe while the agent was running since `2026-12-14T22:57:13Z`
  — worth confirming this is expected bar-boundary staleness and not a stalled loop.
- `data/raw/macro/GLD.xlsx.tmp` (546,083 B) is a leftover temp file beside `GLD.xlsx` (545,983 B).
- `docs/contracts.md:238-240` still claims there is "no JavaScript and no external asset dependency" —
  stale since SSE and inline JS exist. Fix in Phase 11 docs refresh (or earlier if you prefer).
- `Gold Bot Dashboard.lnk` is **tracked in git** and contains an absolute path; the launch identity work
  must handle that before Pages sanitisation.
- The desktop "Marketing Bot" shortcut is an **unrelated WhatsApp project**; this repo's shortcut is
  `Gold Bot Dashboard.lnk`. No action needed inside this repository.

---

**Phase 0 ends here. No Phase 1 work has begun. Awaiting review.**
