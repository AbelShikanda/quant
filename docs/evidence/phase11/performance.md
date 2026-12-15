# Phase 11 performance measurements (current environment)

Command:

```powershell
.venv\Scripts\python.exe tools\measure_phase11.py
```

Raw output: `docs/evidence/phase11/performance.json`.

Method: synthetic ledger from `tests/test_live_dashboard.py::_populate_ledger`; temporary stores
for intelligence, predictions, policies, research and snapshots; optional services empty /
unconfigured; loopback server on an ephemeral port; 15 samples per endpoint after one warm-up;
median and p95 reported. Python 3.12.10, win32.

**Baseline caveat:** no Phase 0 performance baseline was recorded, so "vs Phase 0" deltas are
**UNVERIFIED / not computable**. These numbers are current-environment measurements only, not a
production guarantee.

## Dashboard state and UI render

| Metric | Value |
|---|---|
| `/api/state` response size | 23,188 bytes |
| `load_state` JSON size | 19,575 bytes |
| `load_state` median | 200.979 ms |
| `load_state` p95 | 294.394 ms |
| `load_state` Python heap peak (`tracemalloc`) | 17,115.8 KiB |
| Rendered `/` HTML size | 214,663 bytes |
| `render_page` median | 0.526 ms |
| `render_page` Python heap peak (`tracemalloc`) | 773.4 KiB |

`tracemalloc` is Python allocation peak, not process RSS. UI first paint, browser memory and
360 px rendering were not measured in a browser (**HUMAN_JUDGMENT** / not run).

## New read endpoints

| Endpoint | Bytes | Median ms | p95 ms |
|---|---:|---:|---:|
| `/api/v1/system/versions` | 632 | 40.509 | 60.302 |
| `/api/v1/system/services` | 978 | 2.329 | 19.008 |
| `/api/v1/deployment` | 382 | 12.545 | 16.182 |
| `/api/v1/market/snapshot` | 2,270 | 16.088 | 32.492 |
| `/api/v1/intelligence/latest` | 404 | 15.611 | 16.970 |
| `/api/v1/intelligence/assessments` | 193 | 10.568 | 26.536 |
| `/api/v1/predictions/latest` | 980 | 3.324 | 15.678 |
| `/api/v1/predictions/calibration` | 864 | 15.760 | 16.295 |
| `/api/v1/policies` | 223 | 15.799 | 16.462 |
| `/api/v1/policies/active` | 223 | 6.623 | 16.345 |
| `/api/v1/research/runs?limit=3` | 211 | 15.861 | 27.062 |
| `/api/v1/governance` | 1,950 | 61.708 | 83.106 |
| `/api/state` | 23,188 | 253.025 | 1,345.414 |

Note: `/api/state` includes the server-side state assembly/read cost, so its tail can exceed the
in-process `load_state` median under load; the synthetic ledger is small. Endpoint values reflect
empty optional stores (`MISSING`/`NOT_CONFIGURED`), not populated research/prediction data.

## SSE egress

- First `/api/stream` state event: 23,354 bytes (server default `refresh_seconds = 2.0`).
- Estimated egress at that rate: **700,620 bytes/minute (~684 KiB/min)** while a client is connected.
- Actual network/browser egress and long-run memory were not measured (**UNVERIFIED**).

## Snapshot build

- `snapshot.capture_snapshot` on the synthetic ledger: median **28.965 ms** over 10 captures.

## Service memory

- Per-service process memory (intelligence worker, prediction worker, research worker) was **not
  measured** in this pass. Optional services were not left running in the evidence environment.
  Use OS tooling (Task Manager / `Get-Process`) when running them live; this remains an open
  measurement item.
