# Phase 11 evidence pack

Generated during the Phase 11 hardening pass on 2026-12-15. Every entry is a command that was run
locally in this repository, or is explicitly marked **UNVERIFIED** / **HUMAN_JUDGMENT**.

## 1. Frozen execution/risk surface

Command (via helper script): SHA-256 over the 17 paths pinned in `tests/test_boundaries.py`.

- Result: **17/17 unchanged**. Full table with hashes: `docs/evidence/phase11/frozen_hashes.txt`.
- Enforced by: `tests/test_boundaries.py::test_frozen_execution_files_unchanged`.

## 2. Full test suite

Command:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Result: 311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests) (transcript tail in `docs/evidence/phase11/pytest_tail.txt`).

## 3. Targeted hardening tests

- `.venv\Scripts\python.exe -m pytest tests\test_execution_precondition.py tests\test_live_dashboard.py -q`
  → **44 passed**.
  - `/api/agent/execute` wrong phrase → 400 (existing contract).
  - Correct phrase on stale ledger → HTTP 409 `precondition_failed` before any subprocess spawn.
  - Risk halts (`kill_switch`, daily halt, max drawdown halt) and non-`ENTER_LONG` states rejected.
  - Explicit `override` bypasses the dashboard precondition only (broker preflight still runs in `demo-send`).
  - POST body > 8 MiB → 413 before body read; invalid `Content-Length` → 400.
- `.venv\Scripts\python.exe -m pytest tests\test_deployment.py tests\test_ui.py tests\test_pwa.py tests\test_pages_build.py -q`
  → **25 passed** (before the final reproducibility test was added).
- `.venv\Scripts\python.exe -m pytest tests\test_pages_build.py tests\test_deployment.py -q`
  → **13 passed** (after adding the reproducibility test).

## 4. Static Pages builder and verifier

```powershell
.venv\Scripts\python.exe tools\build_public_site.py --out <temp>/pages
.venv\Scripts\python.exe tools\verify_public_site.py <temp>/pages
```

- Build writes: `index.html`, `preview/index.html`, `404.html`, `.nojekyll`, `version.json`,
  `build.json`, `assets/{icon-192,icon-512,apple-touch-icon}.png`.
- Determinism: two builds with fixed `SOURCE_DATE_EPOCH=1765764000` are byte-identical across all
  files (`tests/test_pages_build.py::test_repeated_builds_are_byte_identical_with_fixed_source_date_epoch`).
- `version.json` has `preview: true`, `live_data: false`, `pages_url: null`.
- Verifier test seeds a `.env`, a local absolute path, and a live `/api/` fetch; each is rejected
  (`tests/test_pages_build.py::test_verifier_blocks_seeded_leaks`).
- **UNVERIFIED**: GitHub remote workflow run, Pages entitlement and live URL. No `gh` API call or
  push was performed; `config/version.yaml` `pages.url` remains `null`.

## 5. UI script syntax

Extract inline `<script>` blocks from `render_page` and `render_feedback_page`; then:

```powershell
node --check <temp>/ui_main.js
node --check <temp>/ui_feedback.js
```

Result: exit code 0 for both (Node v22.17.1).

## 6. Security / boundary checks included in the suite

- `tests/test_boundaries.py`: frozen file SHA-256 table (17 files), no execution imports in
  foundation/AI packages, no AI imports in execution modules.
- `tests/test_pwa.py`: service worker excludes `/`, `/feedback`, `/health`, `/api/` from any cache;
  CSP includes `manifest-src 'self'`, `worker-src 'self'`, `base-uri 'none'`, `form-action 'self'`.
- `tests/test_pwa_proxy.py`: proxy refuses non-loopback bind without `--allow-lan` + token of at least
  24 characters; token comparisons; upstream must be loopback HTTP; no execution authority strings.
- `tests/test_deployment.py`: token never returned; `VERIFIED` only from an HTTPS `html_url` in a
  response object; 404/error/invalid JSON stay `CONFIGURED_UNVERIFIED`.

## 7. Local synthetic drills and performance measurements

- `python tools/drill_phase11.py` → exit 0 (`docs/evidence/phase11/drills.md` + `.json`):
  optional intelligence loopback service started, was killed and became unreachable; dashboard
  `/api/state` stayed HTTP 200 and readable; intelligence endpoint degraded to
  `unavailable`/`MISSING`/`NOT_CONFIGURED`; `system/services` stayed `ok`; after the dashboard was
  stopped, `goldbot.ledger.Ledger` appended a second decision and `load_state` read it (decision
  count 1 → 2). **Synthetic local only — no live MT5/real agent.**
- `python tools/measure_phase11.py` → exit 0 (`docs/evidence/phase11/performance.md` + `.json`):
  `/api/state` 23,188 bytes, median 253.025 ms, p95 1,345.414 ms; new endpoint medians 2.3–61.7 ms;
  SSE first event 23,354 bytes → estimated 700,620 bytes/min at 2 s refresh; snapshot capture median
  28.965 ms; rendered HTML 214,663 bytes, render median 0.526 ms. `tracemalloc` peaks: state
  17,115.8 KiB, render 773.4 KiB. No Phase 0 baseline exists, so deltas are **UNVERIFIED**.

## 8. Not run in this pass (honest gaps)

- Live failure-independence drills: kill MT5 / kill dashboard / kill real intelligence worker while
  the demo agent trades — **NOT RUN** (requires a live MT5 terminal and broker demo session).
- Kill-switch and reconnect drills re-run — **NOT RUN**; promotion-gate items remain open.
- DB locked / disk full / network down fault injection on live processes — **NOT RUN**.
- Browser first paint, per-service process RSS/memory — **NOT MEASURED**.
- Lighthouse PWA installability, manual offline cache inspection in DevTools, real-browser 360 px
  no-horizontal-scroll check — **HUMAN_JUDGMENT** / not run by agent (mobile bottom nav markup,
  order and 44 px CSS targets are mechanically tested in `tests/test_ui.py`).
- Phone install with local CA/certificate — **HUMAN_JUDGMENT**; requires owner cert/CA and trusted
  device, and remains gated behind the token proxy.
- GitHub Pages remote deployment / repo visibility — **UNVERIFIED** (`gh auth status` timed out
  trying to log in to github.com; nothing was pushed).

## 9. Release and Pages verification (post-Phase-11 follow-up)

- Added local Settings UI (`/settings`) + `/api/v1/ai/settings` for advisory AI integration
  configuration (provider/base URL/model/write-only key/timeout/retries/budget), plus read-only
  `/operations`. Keys are stored only in gitignored `data/dashboard/ai_settings.json`, never returned
  by APIs or rendered back; explicit `QUANTMENT_LLM_*` env vars override saved values.
- `.github/workflows/release.yml` implements conventional-commit semantic release on pushes to
  `main` and `workflow_dispatch`: `feat:` → minor, `fix:`/`perf:`/`revert:` → patch, breaking → major.
  It updates `config/version.yaml`, commits `chore(release): vX.Y.Z [skip ci]`, pushes tag, creates
  GitHub Release, and dispatches Pages with the new version stamp.
- Verified live:
  - `release` workflow run `49617919223` success → tag **`v0.3.0`**, release
    https://github.com/AbelShikanda/quant/releases/tag/v0.3.0.
  - After the Pages stdlib version-registry fix, `release` run succeeded → tag **`v0.3.1`**; Pages
    workflow run completed success and https://abelshikanda.github.io/quant/ returns HTTP 200 with
    `version.json` `application=0.3.1`, `build.id=20261215T184632Z-a2b29c2`.
- Final local suite: **321 tests passed** (`pytest -q`, exit 0) covering the new settings/API and
  semantic release tests; targeted Pages/release tests passed after the CI fallback fix.
- No promotion claim is made. `AGENTS.md` §8 gates (3 months demo, 100+ trades, positive after-cost
  out-of-sample performance, bounded drawdown, live drills, human sign-off) are not evidenced as met.
- Real-money trading remains prohibited.
