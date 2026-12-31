# Risk Boundary Map

Phase 0 reconnaissance. This document exists to make the "do not touch" surface **provable**, not
merely promised. Every hash below was computed at commit `f8b272a` on 2026-12-15 and must still
match at the end of every later phase.

---

## 1. Frozen execution surface (SHA-256 baseline)

These files carry order submission, exit arbitration, risk limits, demo guards, or the manifest that
supplies those values. **They may not be edited by any phase of the evolution project.**

| File | SHA-256 | Why frozen |
|---|---|---|
| `goldbot/agent.py` | `3b62c3006a73e88f03e78cb6b252f1aad96a2b8d85d8686ad608d0ac3c93d6d7` | live loop, auto-execute decision branch |
| `goldbot/demo.py` | `2c1cc83a313b3c157d1d3685f3dbe44732171081632785abdeb75d264efe5b13` | preflight, override path, `order_send` |
| `goldbot/exits.py` | `df87f09b5374034a3ea8aef2a9a3acfb90a8e75d348391ed65a1668d6a8b3acf` | exit arbitration + precedence |
| `goldbot/killswitch.py` | `918687657601865ee81de78caec86f5292be9758b5e256833406908d11337b7a` | flatten-and-halt |
| `goldbot/strategy.py` | `9d4e3d925d676b4395fc95fbf0d6faa5c19f804d788afbb692a49da88c53eb4a` | decision + sizing |
| `goldbot/fusion.py` | `7c2da0c11ed086a2d066dcfabe9fac220eeb96054f97ca1cab225369536698f9` | entry threshold logic |
| `goldbot/overseer.py` | `8f09837dd5c37d8d2ecaa2f6bcf04c10d887324558b639439c797b85d3c8993b` | referee verdict |
| `goldbot/risk_corr.py` | `29fd8da3603dcf7260b8fbeac7c9e1ba8f3478e678df9735221090a7e287b704` | risk correlation |
| `goldbot/ledger.py` | `20f50dba4f88a8ad96400804cbcecf01bf61f8b27349656090ece7d699661a96` | single-writer ledger |
| `goldbot/data.py` | `d89443475d28d51619ec24117f559d04104dcf05003f4f491e743dbfd4c6f928` | MT5 feed, macro loaders, DuckDB store |
| `goldbot/contracts.py` | `55ea56828f9fcfe85525f530f5538963c727a5cf4b90371f499f2aee405dccd9` | shared typed contracts |
| `goldbot/reconcile.py` | `616ebdbaecf0b5ff2b438e358147ce73e8a8c81aaf6ed74b8b0178f80c8191a2` | broker/ledger reconciliation |
| `goldbot/manifest.py` | `3aed390a946186bc2f6a85f57e1917ee1d2e2b6b8a47f970f524773abcbb244c` | manifest hashing |
| `config/scope.gold.v1.yaml` | `d2f86ed7fbc2dd0e723f3437d087e724eb96abe7172aff8ca3651d5e1116969a` | scope, risk, fusion, exit parameters |
| `config/profiles/standard_1k.yaml` | `6d3bc4c0bdb2054d53d399dca483ef06306ef2bb6e3a9575aefbf9d57c59eeaf` | promotion-eligible profile |
| `config/profiles/micro_50.yaml` | `976ee69910a588631a060b5033aefeb63d2b4a815c8f54ffdd6ea29382a399a3` | risk-bearing override |
| `config/profiles/micro_100.yaml` | `dfe607627ad4845600222628212ade7c2c04cb45bbcc2ca2360778beae916391` | high-risk override (owner-approved) |

Change record 2026-12-31: at the owner's explicit instruction, `goldbot/data.py` and the scope manifest were revised to use the confirmed H.10 release date for newest-observation freshness and to set `broad_usd`'s staleness tolerance to 10 days to match the weekly publication cadence. The baseline hashes above were updated. No risk, sizing, leverage, order, or exit parameters changed.

**Also frozen in behaviour (not file-frozen because UI phases must edit them):**
`live_dashboard.py` control-plane handlers, their confirm phrases, timeouts, argument construction,
and `live_dashboard_ui.py`'s `AUTO EXECUTE`, `Start Agent`, `Stop Agent`, `KILL SWITCH`,
`DEMO OVERRIDE`, `Accept & Execute`, `END TRADE`, `RESUME TRADING`, `Shutdown Dashboard` semantics.

---

## 2. The single authoritative execution path (confirmed)

```
closed M15 bar
  └─ agent.run_agent_loop (agent.py:278 loop)
       ├─ blockers first: stop file (:298), kill-switch halt file (:301), max_iterations (:304)
       ├─ strategy.decide(...)  (:349)  → StrategyDecision
       ├─ ledger.record_decision(...) (:365)
       └─ if auto_execute and decision == "ENTER_LONG"  (:384)
            ├─ skip if any open position                     (:387)
            ├─ skip if halt file appeared mid-loop           (:389)
            ├─ skip if daily_halt or max_drawdown_halt       (:391)
            └─ else demo.run_demo_order(..., send=True,
                     authorization_mode="standing", ...)    (:410-424)
                     └─ full preflight → order_send
```

Exits are **not** driven by that branch. Two separate mechanisms exist:

1. **Broker-side protection** — SL/TP are attached to the order at submission.
2. **Engine-side arbitration** — `exits.ExitEngine` produces `ExitDecision`s that are applied by the
   agent/paper paths; risk exits are veto-immune per `contracts.ExitDecision` semantics and
   `AGENTS.md §3`.

**Consequence for this project:** any new AI/intelligence layer is *observation only*. It has no
call site in the tree above and must never gain one.

---

## 3. Demo-only / live-exclusion boundary

| Guard | Implementation | Evidence |
|---|---|---|
| Account must be demo | `account.trade_mode != 0` → exit code 2 | `agent.py:198-203` |
| Expected login must match | mismatch → exit code 2 | `agent.py:192-197` |
| Terminal algo trading on | `trade_allowed` false → exit 2 | `agent.py:211-213` |
| Python trade API enabled | `tradeapi_disabled` true → exit 2 | `agent.py:214-216` |
| Manifest declares no real money | `market.real_money_allowed: false` | `config/scope.gold.v1.yaml` |
| Phrase gates | `SEND DEMO ORDER`, `FLATTEN AND HALT`, `RESUME TRADING`, `END TRADE`, `SHUT DASHBOARD` | `live_dashboard.py:2426, 2530, 2565, 2648, 2829` |
| DEMO OVERRIDE | bypasses macro/fusion gates, still demo-only, still logged | `demo._build_override_preflight` `demo.py:920` |

The brief says the DEMO OVERRIDE must not be widened into a live bypass. Nothing in Phase 1-11 may
relax `trade_mode`, `real_money_allowed`, the login check, or the phrase gates.

---

## 4. Where each new component may and may not attach

| New component | Allowed dependency | Forbidden | Enforcement idea (Phase 1) |
|---|---|---|---|
| Market snapshot provider | read-only MT5 fetch **in its own process** or replay from Parquet | writing the ledger; importing `demo`/`agent` | import-allowlist test |
| Intelligence service | contracts + snapshot provider + model gateway | `demo`, `agent`, `killswitch`, `ledger` write API | AST import scan test |
| Model gateway | `httpx` (or local HTTP), stdlib | any trading module | import scan |
| Research engine | `backtest`/`walkforward`/`paper` import, read-only ledger | modifying running policy objects, editing frozen files | hash check + policy registry |
| Adaptive policy store | new SQLite DB | `config/scope.gold.v1.yaml`, profiles, risk keys | schema-level protected-key list |
| Dashboard UI | new read-only endpoints | new write paths; changes to existing control endpoints | route table snapshot test |
| PWA/Pages | static assets, `docs/` | anything under `reports/`, `data/`, `.env`, ledgers | build-time secret/private-path scan |

**Protected parameter list** (research/adaptive engine must never write): risk percentages, daily-loss
halt, max drawdown, kill switch, stop protection, notional/exposure caps, broker permissions,
execution mode, execution authorizations, all values sourced from the frozen manifest/profiles.

---

## 5. Verification procedure for every later phase

Run and record:

1. `git diff --stat` must show no path from the frozen table above.
2. `Get-FileHash -Algorithm SHA256` on the frozen list must equal the table in §1.
3. `pytest` must report ≥217 passed with no deselects, and the following must be green:
   `test_agent_auto_execute`, `test_demo`, `test_demo_intent_first`, `test_exits`, `test_overseer`,
   `test_strategy`, `test_fusion`, `test_order_request`, `test_check_order`, `test_reconcile`,
   `test_ledger`, `test_drill`, `test_no_chart_assumption`, `test_live_dashboard`.
4. Behavioural assertions that must never change:
   - `auto_execute` defaults **on** when the dashboard starts the agent
     (`tests/test_live_dashboard.py:435`).
   - `/api/agent/execute` rejects anything other than `SEND DEMO ORDER` (`:711`).
   - The dashboard never imports MT5 (`:706`).
   - The dashboard never mutates ledger bytes (`:370`).
5. Manual: start the agent with AI disabled and unconfigured; confirm an `ENTER_LONG` still reaches
   `demo.run_demo_order` with `authorization_mode="standing"` (log line `AUTO EXECUTION: running
   guarded order send (standing)` at `agent.py:408`).

## 6. Known residual risks (honest)

| # | Risk | Class |
|---|---|---|
| 1 | The dashboard holds module-global agent state; a server restart orphans a running agent (a child keeps writing the ledger). | INFERRED from `_AGENT_PROCESS` design; not tested. |
| 2 | `/api/agent/start` defaults `auto_execute` to true. Any new UI that posts to it without an explicit body arms automatic execution. | CONFIRMED (`_payload_flag` default true, `:2071`). Any new start button must send an explicit value. |
| 3 | `DEMO OVERRIDE` is reachable from the same panel that will grow new AI context. | CONFIRMED (`overrideBlocksToggle`, `ui:2824`). It must not be moved next to AI controls without review. |
| 4 | The `Accept & Execute` gate is enforced client-side plus server phrase-check; there is no server-side "preflight PASS" precondition on `/api/agent/execute`. | CONFIRMED (`:2424-2477` reads only the phrase). Pre-existing; out of scope to change, but must be documented, not "fixed" silently. |
| 5 | Loopback-only + same-origin is the *entire* auth model. Any LAN/PWA exposure requires real auth first. | CONFIRMED. |
| 6 | Ledger is in WAL mode and dashboards open `mode=ro`; a research worker must never open it read-write. | CONFIRMED (`ledger.py` lock, `live_dashboard.py:118`). |
