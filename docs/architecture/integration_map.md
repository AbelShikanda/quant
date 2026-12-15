# Integration Map

Phase 0 reconnaissance — every inbound surface, every outbound side effect, and the provenance of
every metric the operator can currently see. Read from `goldbot/` at `f8b272a`; runtime figures from
a live probe of `127.0.0.1:8010` on 2026-12-15.

---

## 1. HTTP surface (all endpoints currently in existence)

**Auth model:** none. Server binds loopback only (`_validate_host`, `live_dashboard.py:2968`).
POSTs additionally require `Content-Type: application/json` and a same-origin `Origin`/`Host` match
(`_same_origin`, `:2187`; enforcement `:2398-2403`). No CSRF token, no session, no API key.

### GET

| Path | Handler | Returns | Side effects |
|---|---|---|---|
| `/`, `/index.html` | `:2280` | Full HTML page with embedded state | none |
| `/feedback` | `:2292` | Feedback page HTML | none |
| `/api/state` | `:2303` | `{"v":1,"state":{...}}` (≈165 KB) | none |
| `/api/agent/status` | `:2314` | `{"v":1,"agent":{...}}` | none |
| `/api/feedback?sort=&descending=&status=&type=` | `:2325` | feedback rows | none |
| `/api/feedback/markdown?id=` | `:2339` | Markdown ticket | none |
| `/feedback/assets/<name>` | `:2352` | image bytes (whitelisted name regex, path-escaped) | none |
| `/api/stream` | `:2377` | SSE `event: state` every `refresh_seconds` | none (long-lived) |
| `/health` | `:2381` | `{"v":1,"ok":true,"read_only":true,"no_mt5_connection":true,...}` | none |
| `/favicon.ico` | `:2385` | 204 No Content | none |
| anything else | `:2393` | 404 text | none |

### POST (control plane — each spawns a guarded CLI subprocess)

| Path | Confirm requirement | Subprocess | MT5 contact |
|---|---|---|---|
| `/api/agent/start` | none; JSON `auto_execute` (default **true**) | `goldbot.cli agent … [--auto-execute]` | yes (agent) |
| `/api/agent/stop` | none | writes stop file / terminates child | no |
| `/api/agent/execute` | `confirm == "SEND DEMO ORDER"` | `goldbot.cli demo-send --send --confirm-order …` | **yes, can place a demo order** |
| `/api/agent/decline` | `reason` non-empty | `goldbot.cli decline` | no |
| `/api/wgc/reconfirm` | none | `goldbot.cli wgc-check` | no |
| `/api/agent/clear-halt` | `confirm == "RESUME TRADING"` | `goldbot.cli clear-halt --confirm-clear` | yes |
| `/api/agent/kill-switch` | `confirm == "FLATTEN AND HALT"` | `goldbot.cli kill-switch` | **yes, flattens all XAUUSD demo positions** |
| `/api/refresh-macro` | none | `goldbot.cli refresh-macro [--input]` | no (network) |
| `/api/agent/close-position` | `confirm == "END TRADE"` + `ticket` | `goldbot.cli close-position --ticket …` | **yes, closes that position** |
| `/api/account/settings` | blocked while agent running | none (writes `data/dashboard/account.json`) | no |
| `/api/agent/profile` | key ∈ {`micro_50`,`micro_100`,`standard_1k`} | none (in-memory server state) | no |
| `/api/feedback/create|update|delete|screenshot` | — | none (feedback DB only) | no |
| `/api/server/shutdown` | `confirm == "SHUT DASHBOARD"` | stops agent then server | no |

**Invariant to preserve:** automatic entry/exit execution happens **inside the agent process**
(`agent.py:384-495`), not through these endpoints. The endpoints are an *additional* manual path that
already existed. Neither may be re-routed through any new AI layer.

**Timeouts (confirmed):** execute 90 s (`:2446`), WGC 90 s, kill switch 90 s, macro refresh 300 s,
close-position 60 s, clear-halt/decline 30 s. All are `subprocess.run(..., capture_output=True)`.

---

## 2. Exact subprocess command lines (these are the execution boundary)

```
python -m goldbot.cli agent
  --manifest <ROOT>/config/scope.gold.v1.yaml
  --account-profile <ROOT>/config/profiles/<profile>.yaml
  --macro-dir <ROOT>/data/raw/macro
  --broker-utc-offset-minutes <int>
  --expected-login <int>
  --ledger <ledger path>
  --interval-seconds <float> --bars <int> --context-bars <int>
  [--auto-execute] [--stop-file <path>]                          # live_dashboard.py:1452

python -m goldbot.cli demo-send
  --manifest … --account-profile … --macro-dir …
  --broker-utc-offset-minutes <int> --confirm-broker-offset
  --expected-login <int> --send --confirm-order "SEND DEMO ORDER"
  --ledger <path> --report <ROOT>/reports/demo.execution.json
  [--override-blocks]                                            # :1496

python -m goldbot.cli kill-switch  …                              # :2055
python -m goldbot.cli clear-halt --confirm-clear "RESUME TRADING" …# :2043
python -m goldbot.cli close-position --ticket … --symbol XAUUSD --reason "operator request" --ledger …  # :1550
python -m goldbot.cli decline --ledger … --reason …               # :1534
python -m goldbot.cli refresh-macro --manifest … --macro-dir … --ledger … [--input …]                    # :1570
python -m goldbot.cli wgc-check                                   # :2031
```

Python interpreter is `ROOT/.venv/Scripts/python.exe` when present, else `sys.executable`
(`_python_command`, `:1445`).

---

## 3. External data sources and their integration points

| Source | File/endpoint | Loader | Data used | Cadence |
|---|---|---|---|---|
| MT5 terminal | Python API (`MetaTrader5`) | `data.MT5DataFeed` (`data.py:461`) | M15 + H4 bars, tick, account, terminal, positions, order_check/order_send | every agent loop (15 s default) |
| FRED / ALFRED | CSV downloads in `data/raw/macro/` (`DFII10.csv`, `DTWEXBGS.csv`, `T10YIE.csv`, `ALFRED_DTWEXBGS.csv`) | `load_fred_csv` (`data.py:841`) | real yield, broad USD, breakeven | refresh-macro; manifest stale limits |
| US Treasury | `TREASURY_REAL_YIELD.csv` | `load_treasury_real_yield_csv` (`:927`) | real yield cross-check | refresh-macro |
| SPDR GLD | `GLD.xlsx` | `load_gld_xlsx` (`:955`) | ETF holdings/flows | refresh-macro |
| CBOE GVZ | `GVZ.csv` | `load_gvz_csv` (`:1005`) | gold volatility index (diagnostic) | refresh-macro |
| CFTC COT | `COT.csv`, `COT_YYYY.zip` | `load_cot_csv`/`load_cot_zip` (`:1044`,`:1077`) | managed-money positioning | weekly |
| WGC / IMF | `data/manual/wgc/*.xlsx` (human download) | `wgc.py` | central-bank holdings — **weight 0, HUMAN_JUDGMENT, not consumed by the overseer** | monthly, human |
| Economic calendar | hard-coded 2026 list | `econ_calendar.py` | FOMC/CPI/NFP/PCE/auction blackouts | code release / quarterly human refresh |
| WGC download URL | `gold.org` XLSX URL constant | `live_dashboard.py:943` | reconfirm helper only | manual |

**No news feed, no sentiment provider, no third-party market-data API, no LLM provider exists today.**
Everything the UI shows is either MT5, a local file, or a derived calculation over them.

---

## 4. Metric provenance — every dashboard element

This is the authoritative answer to "where does each number come from". Source tables are in
`reports/demo.execution.ledger.sqlite` unless stated. Assembled by `load_state()`
(`live_dashboard.py:474-933`) + `_state()` (`:2848`).

| UI element (id) | Field path | Origin | Freshness rule |
|---|---|---|---|
| Brand / header | static text | `render_page` (hard-coded `GOLD BOT`) | n/a |
| Mode chip | `state.mode` | `strategy_runs.summary_json.mode`, else inferred from order states (`:729-737`) | per request |
| Profile chip / name | `state.account_profile` | `strategy_runs.summary_json.account_profile` | per request |
| Bot chip (RUNNING/STOPPED) | `state.agent.running` | in-process `_AGENT_PROCESS` + pid liveness (`_agent_status` `:165`) | per request |
| MT5 chip | `state.mt5.status` | `snapshots.market_json.terminal.connected` (last snapshot), **not live** | stale if no new snapshot |
| Risk chip (DD / KILL) | `state.current_drawdown_pct`, `state.kill_switch` | `snapshots.market_json.risk_state` | last snapshot |
| Upstream dot/text | `state.upstream.{state,age_seconds,last_write_utc}` | max write across `chart_bars/orders/fills` (`:640-708`) | live ≤60 s (`UPSTREAM_STALE_AFTER_SECONDS`) |
| Bid / ask | `state.upstream.bid/ask` | `snapshots.market_json.symbol_tick` | last snapshot |
| Kill-switch banner | `haltBanner` | `reports/kill-switch.halt` file existence (`:2900`, `_exec_quality.halt_flag`) | per request |
| Account chip + panel | `state.account_settings`, `state.expected_login`, `state.account_login`, `state.agent_terminal_connected` | `data/dashboard/account.json` + run summary | per request |
| Profile spec panel | `state.profile_spec`, `state.selected_profile` | `config/profiles/*.yaml` via `_profile_spec` (`:1368`) | per request |
| Mission gates (7) | `state.promotion` | `_promotion_gates` (`:1735`) — ledger queries for trades, drawdown, drills, sign-off files | per request |
| Fundamental score | `state.fundamentals.score` | `snapshots.fundamentals_json.score` | last snapshot |
| Fundamental components / missing / stale | `state.fundamentals.components` | same JSON via `_fundamental_components` (`:448`) | last snapshot |
| Technical score, indicators, triggers | `state.technicals.*` | `snapshots.technicals_json` | last snapshot |
| Fusion combined / entry candidate / reasons | `state.fusion.*` | `snapshots.fusion_json` | last snapshot |
| Overseer verdict / decision / side / confidence | `state.overseer.*` | `snapshots.overseer_json` | last snapshot |
| Gate blocker text | `state.gate_blocker` | derived: missing inputs → stale inputs → fusion reasons (`:806-813`) | last snapshot |
| Manager orb decision + status | `state.latest_decision.decision_type`; `agent.running` → THINKING/IDLE (`ui:1011-1012`) | `strategy_decisions.payload_json` | last decision |
| Decision anatomy numbers | `anFund/anTech/anCombined` | `latest_decision` technical/fundamental/combined scores | last decision |
| ATR value | `kvTechAtr` | `technicals.indicators.atr` | last decision |
| Vitals: blackout / next event | `exec_quality.blackout_active`, `next_event` | **live** `econ_calendar.blackout_at(now)` (`:1596`) | computed at request time |
| Vitals: spread p50/p99/limit | `exec_quality.spread` | `reports/spread_history.csv` via `spread.report()` | file age |
| Vitals: news stress | `exec_quality.news_stress` | `reports/news_stress.json` | file age |
| Vitals: tick check | `exec_quality.tick_backtest` | `reports/tick_backtest.json` | file age |
| Vitals: exits recorded | `exec_quality.exits` | `positions.close_reason` count | per request |
| Vitals: H4 trend | `exec_quality.h4_fast/slow` | latest `strategy_decisions.payload_json.technical.indicators` | last decision |
| Vitals: demo trades / P&L | `eqDemoTrades`, `eqDemoPnl` | `positions` aggregate (`_position_aggregate` `:209`) | per request |
| Opportunity card | `signalScore`, `oppFundScore`, … | `fusion.combined_score`, `fundamentals.score`, `technicals.score`, `overseer.verdict`, `gate_blocker` | last snapshot |
| Accept & Execute enabled | client-side gate | enabled only when preflight PASS **and** decision is `ENTER_LONG` (JS, `hint` text at `:3088`) | — |
| Candlestick chart | `state.chart_bars` (200 rows) | `chart_bars` table (`timeframe='M15'`) written by the agent each loop (`agent.py:359`) | `describeChartFreshness` (JS `:1791`) |
| Live positions | `state.open_positions` | `positions WHERE close_time_utc IS NULL` | per request |
| Position aggregate / traces | `state.position_aggregate`, `state.position_traces` | `positions` + `orders` + `logs` chain (`_position_traces` `:253`) | per request |
| Recent orders / fills / decisions / logs / incidents | `state.*` lists (bounded by `max_rows=25`) | respective tables | per request |
| Equity curve summary | `state.equity_curve` | run summary + closed positions' realized PnL (`:796-804`) | per request |
| Terminal log pane | `state.agent_logs` | in-memory deque of child stdout/stderr (`_AGENT_LOG`, maxlen 300) | per request |
| Connection banner | client state | SSE/poll health (`checkConnectionHealth` `:1955`) | 5 s / 15 s |
| Notifications | `state.notifications` | `_build_notifications` (`:1154`) — live macro freshness, ledger drill proofs, WGC human item | per request |
| Feedback page | `/api/feedback` | `data/feedback/feedback.sqlite` | per request |

### Facts the UI does **not** have today (do not invent them)

- No H1 or D1 series (`data.py:473` only maps M15/H4).
- No news headlines, no sentiment, no AI assessment, no prediction, no probability, no research status,
  no model/provider health, no GitHub/Pages status.
- No version/build identifier anywhere in the UI.
- No per-service health beyond `agent.running` + last-snapshot MT5 state.
- No data-source timestamp per metric besides `generated_at_utc` and `upstream.last_write_utc`.

---

## 5. Update channels

| Channel | Mechanism | Interval | Payload |
|---|---|---|---|
| SSE | `text/event-stream`, `event: state` | `refresh_seconds` (default 2.0) | full state (~165 KB) |
| Polling fallback | `setInterval` fetch of `/api/state` | on stream failure (`startPolling` JS `:1891`) | full state |
| Agent status | `/api/agent/status` | used by connection health | small |
| First paint | state JSON embedded in `#appState[data-state]` | page load | full state |

**Measured cost:** ~82 KB/s per browser tab. On a phone over LAN this is the first thing that will
feel wrong, and it is why §22 forbids putting analytical payloads into this channel.
