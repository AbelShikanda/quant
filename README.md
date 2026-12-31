# Gold Quantamental Bot

## Live public preview

**Open the GitHub Pages walkthrough:** [https://abelshikanda.github.io/quant/walkthrough/](https://abelshikanda.github.io/quant/walkthrough/)  
GitHub Pages home: [https://abelshikanda.github.io/quant/](https://abelshikanda.github.io/quant/)

[![Quantment Home overview — sanitized synthetic demo](docs/pages-assets/screenshots/01-home-overview.jpg)](https://abelshikanda.github.io/quant/walkthrough/)

*Static sanitized client walkthrough with screenshots of the Home overview, architecture, decision centre, chart,
intelligence, predictions, research, policies, performance, AI settings, operations and mobile experience.
Screenshots use a synthetic demo fixture with masked login fields; no live account, ledger or AI data is shown.*

## v0.7.x — Quantment intelligence platform (additive, advisory-only)

The deterministic strategy, risk and execution layers are unchanged and hash-pinned by
`tests/test_boundaries.py`. The new layer is explicitly advisory and out-of-process:

- **Feature snapshots** (`goldbot/snapshot.py`): point-in-time copy of the ledger's market/decision
  inputs, separate SQLite store, honest `FRESH`/`STALE`/`MISSING` freshness and H1/D1 `UNAVAILABLE`.
- **AI intelligence** (`goldbot/intelligence/`): optional model gateway with kill switch, timeout,
  retries, daily budget and circuit breaker; append-only assessments with expiry.
- **Predictions** (`goldbot/prediction/`): baseline probabilities with a no-lookahead guard,
  immutable horizon rows, offline scoring and honest `INSUFFICIENT_DATA` calibration.
- **Adaptive policies** (`goldbot/policies/`): advisory parameter registry, shadow evaluation and
  human-gated promotion; AI/automation actors are refused and execution/risk parameters are rejected.
- **Research engine** (`goldbot/research/`): reproducible, as-of-filtered feature/regime/importance/
  walk-forward runs with immutable artefacts.
- **Governance** (`goldbot/governance.py`): read-only authority declaration, sanitized gateway state
  and frozen-surface evidence.
- **UI / PWA** (`goldbot/live_dashboard_ui.py`, `goldbot/web/`): QUANTMENT identity, Quant Intelligence
  panel with honest states, enhanced 3D manager orb, installable local PWA and an offline page that
  never shows cached account data. Remote phone access is HTTPS + token-gated (`goldbot/pwa_proxy.py`).

Run the optional services (each is out-of-process and never imported by execution code):

```powershell
.\.venv\Scripts\python.exe -m goldbot.snapshot capture
.\.venv\Scripts\python.exe -m goldbot.prediction worker
.\.venv\Scripts\python.exe -m goldbot.intelligence worker
.\.venv\Scripts\python.exe -m goldbot.research worker
.\.venv\Scripts\python.exe -m goldbot.policies init
```

Quick checks: `python -m pytest -q`; `python -m goldbot.policies list`;
`python -m goldbot.research run --analysis feature_summary`.

### Static GitHub Pages preview

`python tools/build_public_site.py --out dist/pages` builds a sanitized, no-JavaScript project
preview with no ledger/account/AI data, and `python tools/verify_public_site.py dist/pages` scans
the output for forbidden files/markers. The static site includes an interactive-free theme gallery
with Midnight, Obsidian, Aurora, Ember and Daylight samples under `themes/<name>/`. The
`.github/workflows/github-pages.yml` workflow uploads it as a Pages artifact and deploys it with
official Actions. The repository's Pages URL remains `null`
in `config/version.yaml` until it is verified through the GitHub API; this repository does not invent
a URL. `/api/v1/deployment` reports the honest three-state deployment status
(`NOT_CONFIGURED` / `CONFIGURED_UNVERIFIED` / `VERIFIED`) from `goldbot/deployment.py`.

PWA/HTTPS details: `docs/deployment/pwa_install.md`.

### Operator settings and AI integration UI

Open **Settings** in the dashboard header (or `http://127.0.0.1:8010/settings`). The Settings page lets
the owner configure the optional OpenAI-compatible model endpoint (provider, base URL, model, write-only
API key, timeout, retries, daily budget). Saved values live in gitignored
`data/dashboard/ai_settings.json`; the API key is never returned by any API or rendered back. Explicit
`QUANTMENT_LLM_*` environment variables override saved values. For OpenCode Go use base URL https://opencode.ai/inference/go/openai/v1; the gateway sends the required client user agent and per-conversation x-opencode-session header. AI remains advisory only and cannot
execute, size, block or exit trades. `/operations` shows read-only services, governance and deployment
status.

### Automatic semantic release

`.github/workflows/release.yml` runs on pushes to `main` (and `workflow_dispatch`). It reads
conventional commits since the last `v*` tag (`feat:` → minor, `fix:`/`perf:`/`revert:` → patch,
breaking → major, other → no release), updates `config/version.yaml`, commits
`chore(release): vX.Y.Z [skip ci]`, creates and pushes the annotated tag, and publishes a GitHub
Release with generated notes. The Pages workflow deploys the sanitized static preview through
official GitHub Actions artifact/deploy steps when `config/version.yaml` or preview sources change.

---

A quantamental XAUUSD research and trading project. **Gold macro fundamentals define what to
consider; M15 technicals define when to act.** The overseer is a rule-based referee, not a trade
originator. Exits are first-class, especially SELL decisions.

This repository currently implements **M1: the scope manifest and headless validator**, the
**M2 strategy core** (point-in-time macro data, fundamental/technical scoring, fusion, the rule-based
overseer, first-class exits, an event-driven M15/H4 backtest harness, and walk-forward/baseline
controls), and the first **M3 slice**: a persistent SQLite ledger, a paper/dry-run execution replay,
a static read-only report dashboard, and a local read-only live dashboard server that reads the
ledger. **No broker order has been sent.** The MT5 order router, demo execution path, and wizard are
still M3 work.

## Read this first

- `notes.txt` — authoritative product brief. Do not edit.
- `AGENTS.md` — operating guardrails and promotion gates.
- `TASKS.md` — milestone checklist.
- `config/scope.gold.v1.yaml` — the v1 scope manifest.
- `config/scope.broken.sec_edgar.yaml` — deliberately broken scope used to prove the validator fails
  for the right reasons.

## Hard scope

- XAUUSD spot gold only.
- Long-only.
- M15 execution; H4 context.
- Leveraged account model with an explicit **5:1 bot notional cap**. The standard profile keeps
  0.25% base risk and adds a 1.25% minimum-lot risk guard.
- A separate `micro_100` profile allows a $100 account to hold the broker minimum lot by explicitly
  raising risk. It is a **high-risk override**, is not promotion-eligible, and is not a substitute
  for a micro-lot broker.
- Demo first. No real-money trading until all promotion gates in `AGENTS.md` are met.
- Standard risk defaults: 0.25% per trade, 1.5% daily loss halt, 8% max drawdown flatten/halt.

## Setup

Python 3.12 is required.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

The `MetaTrader5` package is Windows-only and requires a running, logged-in MT5 terminal for runtime
preflight checks.

## Run the M2 strategy core

The strategy core is headless and reads every behavior from `config/scope.gold.v1.yaml`. The default
`run` source is a deterministic synthetic fixture so the core can be exercised without network data:

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli run `
  --manifest config/scope.gold.v1.yaml `
  --source synthetic `
  --bars 1200 `
  --equity 10000 `
  --report reports/m2.run.json
```

To pull OHLCV from the running MT5 terminal instead:

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli run `
  --manifest config/scope.gold.v1.yaml `
  --source mt5 `
  --bars 1200 `
  --context-bars 500 `
  --equity 10000 `
  --report reports/m2.mt5.run.json
```

Use `--macro-dir data/macro` to load local `DFII10.csv`, `DTWEXBGS.csv`, `T10YIE.csv`, `GLD.xlsx`,
and `COT.csv`/`COT.zip` files instead of the synthetic macro fixture. Missing files are reported as
missing/stale; they are not forward-filled.

The manifest-parameter demonstration changes only `strategy.fusion.entry_threshold` and shows the
entry count change without a code edit:

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli demo-param `
  --manifest config/scope.gold.v1.yaml
```

The fixed interfaces are documented in `docs/contracts.md`. Verification commands and observed
results are recorded in `docs/m2-evidence.md` and `docs/m3-evidence.md`.

### Walk-forward and baseline controls

The `walkforward` command splits the M15 series into non-overlapping test windows. Each fold uses the
preceding bars as warm-up, suppresses entries outside the test window, and chains equity from the
previous fold. The report includes per-fold metrics and cost-free baseline controls:

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli walkforward `
  --manifest config/scope.gold.v1.yaml `
  --source synthetic `
  --bars 1600 `
  --train-bars 600 `
  --test-bars 200 `
  --mode rolling `
  --random-runs 200 `
  --report reports/m2.walkforward.json `
  --dashboard reports/m2.walkforward.html `
  --show-folds
```

The baselines are buy-and-hold, a simple EMA trend control (50/200 by default), and a random-entry
distribution. They are unlevered, cost-free, 1x-notional controls over the same test windows; they are
not strategy results and are not directly comparable to the strategy's after-cost PnL. The train
window is warm-up only; no parameter fitting is performed yet.

### Account profiles: standard $1,000 and high-risk $100

The base manifest uses the approved leveraged account model with a 5:1 bot notional cap. Select an
explicit profile with `--account-profile`; the strategy never infers a profile from equity.

Standard $1,000 profile:

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli run `
  --manifest config/scope.gold.v1.yaml `
  --account-profile config/profiles/standard_1k.yaml `
  --source mt5 `
  --bars 500 `
  --context-bars 500 `
  --equity 1000 `
  --report reports/m2.mt5.run.1000.json `
  --dashboard reports/m2.mt5.dashboard.1000.html
```

- 5:1 notional cap, 0.25% base risk, 1.25% minimum-lot risk guard.
- At ~$4,114 gold and the latest MT5 ATR, the 0.01 lot stop risk was ~$9.37, or 0.9366% of $1,000.
  That fits the guard and the account trades.
- The strategy reports the risk implied by the final lot-rounded volume, not the pre-rounding budget.

High-risk $100 profile:

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli run `
  --manifest config/scope.gold.v1.yaml `
  --account-profile config/profiles/micro_100.yaml `
  --source mt5 `
  --bars 500 `
  --context-bars 500 `
  --equity 100 `
  --report reports/m2.mt5.run.100.json `
  --dashboard reports/m2.mt5.dashboard.100.html
```

- 50:1 notional cap, 11% per-trade cap, 12% daily halt, 25% max drawdown.
- The 0.01 lot stop risk is ~9.37% of a $100 account. One normal stop is a double-digit loss.
- The profile prints a warning, is marked `promotion_eligible: false`, and the dashboard shows a red
  high-risk banner.
- This exists only because the owner explicitly requested the broker minimum lot on $100. The
  risk-preserving route is a micro-lot broker (0.001 lot or a 1 oz-per-lot contract).

### Read-only dashboard

The dashboard renders a saved JSON run report into one self-contained HTML file. It does not import
MetaTrader5, connect to a broker, place orders, or change scope.

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli dashboard `
  --report reports/m2.mt5.run.1000.json `
  --output reports/m2.dashboard.standalone.html `
  --max-decisions 200
```

The `run`, `walkforward`, and `paper` commands can also emit it directly with `--dashboard <path>`.
The page shows the profile, risk banner, account model, leverage and notional caps, risk limits,
equity curve, trades, paper orders when present, explained decisions, and data-quality counts. Paper
reports carry a `paper_replay` mode badge and a no-broker-order notice.

### Live read-only dashboard (local server)

The `dashboard-live` command serves a live view of a SQLite ledger on loopback only. It is built with
the Python standard library, so it adds no web-framework dependency to the trading process.

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli dashboard-live `
  --ledger reports/live.paper.mt5.1000.ledger.sqlite `
  --port 8000 `
  --refresh-seconds 2 `
  --open
```

Open <http://127.0.0.1:8000/>. The page auto-refreshes, shows the latest run, profile, equity, risk
state, open position, orders, fills, positions, decisions, logs, and incidents, and exposes the same
state at `/api/state` plus `/health`.

- The server binds to `127.0.0.1` or `localhost` only. It refuses any other host.
- It opens the ledger with SQLite `mode=ro` and `PRAGMA query_only=ON` on every request. It never
  creates, migrates, or writes the ledger.
- It does not import MetaTrader5, connect to the broker, place orders, or change scope.
- A missing ledger is a waiting state, not an error and not a new file.
- A completed paper replay is labeled as finished rather than stale. An active run becomes stale when
  its last ledger activity is older than the refresh threshold.
- It is a local-only view. Do not expose it to a network; authentication and any remote-access design
  are separate M3 work.

This static renderer and the local live server are an owner-requested, read-only exception to the
`notes.txt` "no dashboard" non-goal. The wizard remains M3 work.

### Paper execution and the SQLite ledger (M3)

The `paper` command replays closed M15 bars through the real strategy, records every decision,
paper order, paper fill, and paper position in a single-writer SQLite ledger, and can render the same
read-only dashboard. It is an execution and logging exercise: **it never imports an order router and
never calls `order_send`.**

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli paper `
  --manifest config/scope.gold.v1.yaml `
  --account-profile config/profiles/standard_1k.yaml `
  --source mt5 `
  --bars 1600 `
  --context-bars 500 `
  --replay-bars 1600 `
  --equity 1000 `
  --ledger reports/m3.paper.mt5.1000.ledger.sqlite `
  --report reports/m3.paper.mt5.1000.json `
  --dashboard reports/m3.paper.mt5.1000.html
```

- `--replay-bars 0` processes only the latest closed bar. A positive value replays the last N closed
  bars in order. The replay uses the `--equity` value as its starting equity; it does not read the
  live account balance or place orders. The printed `mt5 account` line is the terminal account, not
  the replay equity.
- The paper fill model is a market order at the decision-bar close plus half-spread and configured
  slippage. Protective stops/take-profits use the next bar's high/low, stop first; their order/fill
  price is the stop/target (or the gap open).
- Every decision is persisted in `snapshots`, `decisions`, and `strategy_decisions`. Paper entries and
  strategy exits create `orders` and `fills` rows; protective exits and end-of-replay force-closes
  also create an explicit synthetic `EXIT` decision so the audit chain is complete.
- The ledger is SQLite with WAL and a `.writer.lock` file. Only one process may write. The dashboard
  and analytics are read-only. Use a separate ledger per run; the ledger refuses to mix manifest
  hashes or append a second run ID. Reusing the same run ID is allowed for an idempotent restart.
- The dashboard labels the report `mode: paper_replay`, shows paper orders, and states that no broker
  orders were sent.
- The synthetic fixture and the short MT5 sample are not profitability evidence. The MT5 paper run is
  execution/logging evidence only.

Verification commands and observed results are recorded in `docs/m3-evidence.md`.

## Validate the gold scope

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli validate `
  --manifest config/scope.gold.v1.yaml `
  --report reports/gold.v1.validation.json `
  --markdown reports/gold.v1.validation.md
```

Useful flags:

- `--offline` — skip network checks. Structural and file checks still run. Intended for tests.
- `--no-mt5` — skip the MT5 runtime preflight. Intended for machines without a terminal.
- `--strict` — treat runtime blockers as failures.

Exit codes:

| Code | Meaning |
|---|---|
| 0 | PASS |
| 1 | FAIL |
| 2 | PARTIAL — M1 design checks pass, but a runtime blocker exists |

## Validate the broken scope

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli validate `
  --manifest config/scope.broken.sec_edgar.yaml `
  --report reports/broken.sec_edgar.validation.json
```

This must **FAIL** for specific reasons: unsupported source type, non-gold fundamental input,
missing calibration artifact, missing storage schema, invalid account model, and incomplete exit
precedence. It must not crash.

## Run tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The M2 suite covers point-in-time vintage isolation, SQLite/DuckDB round-trips, fundamental sign
conventions and missing/stale handling, technical H4 forming-bar exclusion, fusion conflicts,
overseer vetoes, exit precedence for both disagreement cases, standard-1k sizing, the $100
standard-profile refusal, micro-100 minimum-lot sizing, profile-overlay immutability, the read-only
dashboard, and the manifest-parameter-change demonstration. The M3 suite adds ledger single-writer
and idempotency coverage, paper replay, and the live dashboard's read-only SQLite access, missing-
ledger handling, active-versus-finished stale semantics, loopback-only binding, and HTTP endpoints.

## Manifest hash and calibration artifact

The overseer calibration artifact contains the deterministic SHA-256 of the manifest. If you edit the
gold manifest, regenerate the artifact:

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli hash-manifest `
  --manifest config/scope.gold.v1.yaml
```

Copy the printed hash into `config/calibration/gold.v1.overseer.json` under `manifest_hash`, or use
the `--write-calibration` helper:

```powershell
.\.venv\Scripts\python.exe -m goldbot.cli hash-manifest `
  --manifest config/scope.gold.v1.yaml `
  --write-calibration config/calibration/gold.v1.overseer.json
```

## Central-bank gold data

Central-bank holdings are a **manual monthly WGC/IMF XLSX** in `data/manual/wgc/`. They are:

- `HUMAN_JUDGMENT`,
- weight **0.00** in the v1 entry score,
- **not consumed by the overseer in v1**.

The validator checks only mechanical properties: file presence, parseability, schema, age, and
reminder/refresh event. Missing or stale files are reported as `HUMAN_JUDGMENT`, not as fabricated
data. The required label is:

> derived from human-downloaded file; weight in entry score = 0; NOT consumed by the overseer (§9) in v1.

## Data sources

The gold manifest declares free sources only:

- MT5 XAUUSD M15/H4 (price and execution)
- FRED CSV (`DFII10`, `DTWEXBGS`, `T10YIE`, etc.)
- ALFRED vintage CSV for point-in-time macro revisions
- U.S. Treasury daily real-yield curve CSV
- CFTC COT ZIP (gold contract `088691`)
- SPDR GLD and iShares IAU holdings archives
- CBOE GVZ CSV
- Manual WGC/IMF central-bank XLSX

Each source declares ToS/legal risk, point-in-time behavior, coverage, cadence, and gap notes. Free
does not mean risk-free; review the legal flags before live use.

## Current M1 status

**M1 gate: PASS (machine-checkable items). Human sign-off is still required.**

The manifest and validator are implemented. The gold scope passes design-time checks and the MT5
runtime preflight. Latest gold run:

```text
overall: PASS
m1: PASS
runtime: PASS
counts: PASS=35, FAIL=0, HUMAN_JUDGMENT=2, SKIP=0, BLOCKED=0
```

MT5 evidence:

```text
terminal: MetaTrader 5 build 6182 at C:\AbelDemoMt5
account: 106806652, FBS-Demo, demo trade mode, USD, equity 1000.00
symbol: XAUUSD, digits 2, point 0.01, spread 31 points
bars: 500 M15 + 500 H4
latest: M15 2026-11-11T21:00:00Z, H4 2026-11-11T20:00:00Z
```

The two remaining HUMAN_JUDGMENT items are:

- `source.wgc_central_bank_manual` — the manual WGC/IMF XLSX is absent; weight is 0.00 and it is
  not consumed by the overseer.
- `human.signoff` — a human must review the per-item report and confirm the labels are honest.

Latest broken-scope run (offline, no MT5):

```text
overall: FAIL
m1: FAIL
counts: PASS=3, FAIL=21, HUMAN_JUDGMENT=1, SKIP=0, BLOCKED=0
```

The broken SEC EDGAR scope fails for specific reasons: unsupported source type, non-gold
fundamental inputs, missing central-bank policy, wrong timeframes/indicators, bad fusion and
overseer rules, missing calibration artifact, incomplete exit precedence, wrong storage model,
missing schema/baseline files, invalid dashboard/runtime boundaries, and missing promotion gates.

## Current M2 status

**M2 strategy core: runnable headless implementation, not yet promoted to execution.**

Implemented:

- fixed contracts in `goldbot/contracts.py` and `docs/contracts.md`,
- point-in-time macro store with in-memory and SQLite/WAL persistence,
- DuckDB OHLCV store with Parquet export,
- headless MT5 M15/H4 puller with broker-time offset support,
- synthetic OHLCV and macro fixtures for tests and demos,
- fundamental engine with manifest weights, signs, transforms, z-scores, staleness, and
  zero-weight diagnostics,
- technical engine with EMA stack, RSI, ATR, structure, H4 context, spread/ATR/session filters, and
  forming-bar exclusion,
- fusion with both-layer requirement, conflict policy, score minimums, and manifest-declared
  triggers,
- rule-based overseer that cannot originate entries and applies veto-immune risk exits,
- exit engine with the full priority ladder,
- event-driven M15/H4 backtest harness with next-bar-open discretionary fills, stop-first
  protective exits, spread/slippage/commission modeling, and JSON decision records,
- ALFRED `realtime_start` vintage ingestion and ALFRED-over-FRED precedence in the macro directory,
- CBOE GVZ diagnostic ingestion,
- session-filter mechanism (disabled by default pending owner confirmation of session hours),
- Sharpe, Sortino, entry-notional, and exposure reporting; gap/spread/missing/stale stress tests,
- walk-forward/out-of-sample splits with non-overlapping test windows, chained equity, and per-fold
  metrics,
- baseline controls (buy-and-hold, simple EMA trend, random-entry distribution) computed over the
  same test windows,
- explicit account-profile overlays for the standard $1,000 account and the high-risk $100 account,
- read-only static HTML dashboard renderer for saved run reports,
- local read-only live dashboard server that reads a SQLite ledger on loopback only.

Evidence:

- `python -m pytest -q` → **89 passed**.
- Synthetic run: 1,200 M15 bars, 75 H4 bars, 10,000 equity → 4 entries/trades, final equity
  10,186.72 on the current fixture.
- Standard $1,000 MT5 run: 1 trade, `LONG 0.01 4114.26 -> 4116.94`, PnL `2.67`, trailing-stop
  exit; entry risk `9.37` = `0.9366%`, within the 1.25% min-lot guard.
- High-risk $100 MT5 run: 1 trade, `LONG 0.01 4114.26 -> 4116.94`, PnL `2.67`, trailing-stop
  exit; entry risk `9.37` = `9.3663%`, under the 11% micro-profile cap but a double-digit loss.
- Manifest-parameter demo: baseline `entry_threshold=0.20` → 4 entries; changed
  `entry_threshold=0.99` → 0 entries, without a code edit.
- Walk-forward synthetic run: 1,600 M15 bars, 600 train bars, 200 test bars, rolling mode → 5
  non-overlapping folds, 10 test-window trades, final equity 10,466.26, max drawdown 0.00% on the
  current fixture. Baseline controls over the same windows: buy-and-hold 5.68%, simple trend 5.51%,
  random-entry mean 2.64% (20 runs). The fixture is still synthetic, not profitability evidence.
- MT5 walk-forward, standard $1,000 profile: 1,600 M15 bars, 500 H4 bars, 5 folds, 1 test-window
  trade, final equity 1,002.67 (+0.27%). Baselines: buy-and-hold -3.32%, simple trend +1.39%,
  random-entry mean -2.10%. The sample is about 16 days; this is execution evidence, not a
  profitability result.
- Walk-forward tests: rolling/expanding folds are non-overlapping; all recorded trades fall inside a
  test window; the aggregate final equity equals the last fold's final equity; baseline results are
  deterministic for a fixed seed.
- Point-in-time test: a revised `DFII10` print is invisible before its knowledge time.
- Exit-precedence tests: fundamentals-only deterioration selects `thesis_invalidated` (80);
  technicals-only deterioration selects `technical_or_profit_trail` (50); risk selects
  `emergency_risk` (100) and is veto-immune.
- Dashboard test: renders the high-risk banner, trades, decisions, and the read-only/no-MT5 notice.
- ALFRED test: `realtime_start` becomes the knowledge time, and an ALFRED file takes precedence over
  the latest-revision FRED file in the macro directory.
- GVZ test: the CBOE diagnostic CSV loads with a next-day knowledge time.
- Session test: an enabled filter blocks a Saturday decision and allows a Friday session decision.
- Stress tests: a gap through the stop fills at the gap open (not the stop), a gap through the
  take-profit fills at the gap open (not the target), and missing/stale macro data is reported, not
  forward-filled.
- Metrics: the report includes `sharpe_daily_annualized`, `sortino_daily_annualized`,
  `daily_return_count`, `average_entry_notional`, `max_entry_notional`, and entry-exposure
  percentages. Sharpe/Sortino stay `null` until at least 20 trading days have closed trades.
- Paper/ledger tests: WAL mode, single-writer lock, idempotent decision/order/fill writes, paper
  replay persistence, protective-exit stop-first behavior, and the `paper` CLI report/dashboard.
- Live dashboard tests: read-only SQLite access, no ledger byte changes, missing-ledger handling,
  active-versus-finished stale semantics, loopback-only host rejection, and HTTP `/`, `/api/state`,
  and `/health` responses.
- Live dashboard evidence: the local server returned HTTP 200 for the page and state against the MT5
  standard paper ledger, reporting `mode=paper_replay`, `profile=standard_1k`, equity `1002.55`, and
  a finished run.
- MT5 paper replay, standard $1,000 profile: 1,600 decision times, 1 paper trade, 2 paper
  orders/fills, final equity 1,002.55 (+0.26%). The trade exited on a trailing stop. This is
  execution/logging evidence, not a profitability result.
- MT5 paper replay, high-risk $100 profile: the same paper trade, final equity 102.55 (+2.55%),
  marked high-risk and not promotion-eligible.
- The 500-bar MT5 paper replay produced 0 orders and 0 trades, which confirms the path does not
  force a trade when the strategy has no entry candidate.

Not yet implemented in M2: automated ALFRED download/replay, iShares IAU (deferred to v2 in the
manifest), manual WGC/IMF XLSX strategy ingestion (still HUMAN_JUDGMENT and not consumed by the
overseer), and raw source snapshot hashing. Walk-forward/OOS splits and baseline controls are
implemented, but the train window is warm-up only; no parameter fitting is performed yet. The
session-filter mechanism exists but is disabled in the manifest until the owner confirms the session
hours.

Not yet implemented in M3: the MT5 broker order router, pre-trade margin/spread/symbol/session
checks, post-trade reconciliation against MT5 deals, the kill switch, reconnect drills, broker-side
daily-loss/max-drawdown flatten/halt enforcement, a live demo execution loop, and the wizard. The
current `paper` command is a replay, not a live loop and not a broker fill. The live dashboard is a
read-only ledger viewer, not an execution component.

## Non-goals for the current M1/M2/M3-paper slice

- No broker order execution. The `paper` command is a replay; it does not call `order_send`.
- No live demo execution loop. The live dashboard is a read-only ledger viewer.
- No wizard.
- No real-money trading.
