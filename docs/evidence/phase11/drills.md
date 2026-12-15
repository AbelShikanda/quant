# Phase 11 local failure-independence drills (synthetic)

Command:

```powershell
.venv\Scripts\python.exe tools\drill_phase11.py
```

Raw output: `docs/evidence/phase11/drills.json`.

Scope limitation: these are **local synthetic drills** using a temporary ledger and temporary
stores. No live MT5 terminal, broker demo session, real agent process, real model provider or live
network outage was involved. They do **not** replace the promotion-gate kill-switch/reconnect
drills or the live MT5-down drill.

## Results

| Check | Result |
|---|---|
| Optional intelligence loopback service started and `/health` returned 200 | CONFIRMED (`intelligence_service_started: true`) |
| Intelligence process killed; port unreachable | CONFIRMED (`intelligence_killed_and_unreachable: true`) |
| Dashboard `/api/state` before kill | HTTP 200 |
| Dashboard `/api/state` after intelligence kill | HTTP 200, ledger state still readable (`dashboard_state_readable_after_intel_kill: true`) |
| Dashboard `/api/v1/intelligence/latest` after kill | HTTP 200 envelope, `ok: true`, `data.status = "unavailable"`, `freshness = "MISSING"`, reason `NOT_CONFIGURED: intelligence store not found; service has not run`, service heartbeat `NOT_CONFIGURED` |
| Dashboard `/api/v1/system/services` after kill | HTTP 200 envelope (`ok: true`), services list returned |
| Ledger writer after dashboard process stopped | Ledger writer appended a second decision (`decision_count` 1 → 2) directly with `goldbot.ledger.Ledger`; `load_state` still reads run `run-live-dashboard` |
| AI provider disabled (`QUANTMENT_LLM_PROVIDER=none`) | CONFIRMED; deterministic dashboard served throughout |

## What this supports

- **I2/I3 local evidence:** the dashboard and deterministic ledger/state path operate with the
  optional intelligence service absent or killed; AI output is not required for state reads.
- **Dashboard not on the write path:** stopping the dashboard does not prevent the deterministic
  ledger writer from recording a new decision; the writer uses the existing frozen `Ledger` class.

## Not run (honest gaps)

- Kill MT5 terminal while the live demo agent is running → dashboard shows `MT5 DOWN` from
  snapshot: **NOT RUN** (requires live MT5).
- Kill dashboard while the live demo agent keeps trading/logging: **NOT RUN** with live agent;
  only synthetic ledger-writer continuation above.
- Kill real intelligence worker during a live assessment run: **NOT RUN**; only loopback server
  kill + absent-store degradation above.
- Kill-switch flatten/halt and reconnect drills: **NOT RUN**; promotion-gate items remain open.
- DB locked / disk full / network down fault injection on live processes: **NOT RUN**.
