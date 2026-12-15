# §27 completion reports — Phases 0–11

Evidence conventions: **CONFIRMED** = command/file/number in this repository; **INFERRED** = not
directly re-measured in this final pass; **UNVERIFIED** / **BLOCKED** / **HUMAN_JUDGMENT** = not
claimed as passed.

Frozen-surface evidence for every phase: `docs/evidence/phase11/frozen_hashes.txt` (17/17 SHA-256
unchanged; checked by `tests/test_boundaries.py::test_frozen_execution_files_unchanged`).

Final full-suite command: `.venv\Scripts\python.exe -m pytest -q` →
311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests) (see `docs/evidence/phase11/evidence.md`).

---

## Phase 0 — Reconnaissance, contracts, readiness baseline

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Map the existing architecture, freeze the execution/risk surface, and define the incremental plan before code changes. |
| 2 | Scope delivered | Reconnaissance docs, risk-boundary map, dependency/integration maps, phase plan, versioning/PWA/Pages/UI design notes, stale-dashboard bug fix. Out: any new runtime feature. |
| 3 | Files created | `docs/architecture/*.md` (recon/plan maps), `docs/versioning/*`, `docs/ui/*`, `docs/deployment/*`; commit `2770ac3`. |
| 4 | Files modified | `goldbot/live_dashboard.py` only for the stale false-positive heartbeat fix (`51a761a`); no frozen path modified. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Local-first SQLite/Parquet/DuckDB; no cloud dependency; AI advisory-only; dashboard stays stdlib + loopback. |
| 7 | Database changes | None; ledger schema unchanged. |
| 8 | API changes | None. |
| 9 | UI changes | Stale status now uses `chart_bars.recorded_at_utc` heartbeat so a live agent is not shown stale. |
| 10 | Version changes | Baseline application `0.2.0`; registry added in Phase 1. |
| 11 | Tests executed | Baseline `pytest` at Phase 0: 217 passed (recorded in plan); regression test added for stale heartbeat. |
| 12 | Execution-boundary verification | Baseline frozen hash table and no-MT5 checks passed; see `tests/test_boundaries.py`. |
| 13 | AI-independence verification | Not applicable yet (no AI layer); deterministic engine unchanged. |
| 14 | Security review | Dashboard loopback-only, read-only SQLite (`mode=ro`); no auth by design at this point. |
| 15 | Performance impact | None; heartbeat query is a single indexed read on existing state load (not re-benchmarked). |
| 16 | Honesty statement | Live probe recordings from the original session are **INFERRED** here (not re-run); manual UI review is **HUMAN_JUDGMENT**. |
| 17 | Remaining tasks + gate | Phase 1 entry required frozen baseline + tests green; met. |

---

## Phase 1–2 — Foundation and read-only snapshot

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Give the platform a single version registry, versioned read API, service-health reporting, migrations, import guards and a read-only feature snapshot. |
| 2 | Scope delivered | `config/version.yaml`, `goldbot/version.py`, `api_v1.py`, `services.py`, `migrations.py`, `snapshot.py`; `/api/v1/system/*` and `/api/v1/market/snapshot`; frozen/AI import guards. Out: strategy/execution changes. |
| 3 | Files created | `goldbot/version.py`, `goldbot/api_v1.py`, `goldbot/services.py`, `goldbot/migrations.py`, `goldbot/snapshot.py`, `config/version.yaml`, `tests/test_foundation.py`, `tests/test_snapshot.py` (commit `090eba4`). |
| 4 | Files modified | `goldbot/live_dashboard.py` (v1 routes); `tests/test_boundaries.py` (frozen hashes + AI import checks); no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Version strings come only from `version.yaml`; v1 envelope `{ok,data}`; optional services write JSON health files out-of-process; snapshot store is separate. |
| 7 | Database changes | No ledger migration; new separate SQLite stores with schema migration metadata in `goldbot/migrations.py` (schema versions: feature/intelligence/prediction/research/policy = 1). |
| 8 | API changes | `GET /api/v1/system/versions`, `GET /api/v1/system/services`, `GET /api/v1/market/snapshot` (v1 envelope). |
| 9 | UI changes | None in this phase (consumed in Phase 8). |
| 10 | Version changes | Application `0.2.0`, API `v1`, registry created with `scope: gold.v1`. |
| 11 | Tests executed | Final full suite (311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests)) covers `tests/test_foundation.py`, `tests/test_snapshot.py`, `tests/test_boundaries.py`. |
| 12 | Execution-boundary verification | Frozen hashes unchanged; foundation candidate imports contain no execution modules (`test_foundation_modules_do_not_import_execution_modules`). |
| 13 | AI-independence verification | Snapshot and API code do not import execution modules; no AI dependency in deterministic path. |
| 14 | Security review | `/api/v1/market/snapshot` is read-only, loopback-only, no account credentials; service health files contain no secrets. |
| 15 | Performance impact | Snapshot build is ledger-read + SQLite write; endpoint latencies not re-measured in this pass (**INFERRED**). |
| 16 | Honesty statement | H1/D1 explicitly `UNAVAILABLE`; missing snapshot returns honest `MISSING`/`UNAVAILABLE` rather than invented values. Runtime health files on the owner machine are **HUMAN_JUDGMENT** to inspect. |
| 17 | Remaining tasks + gate | Intelligence layer entry: foundation tests green; met. |

---

## Phase 3 — Advisory intelligence service

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Add optional, isolated AI macro commentary with no execution authority. |
| 2 | Scope delivered | Model gateway (`none` / `openai_compatible`), kill switch, timeout/retries/daily budget/circuit breaker, strict parsing, append-only assessment store with expiry, worker + loopback server on 8020, dashboard read routes. Out: any trade decision input. |
| 3 | Files created | `goldbot/intelligence/{gateway,service,store,server}.py`, `__init__.py`, `__main__.py`, `tests/test_intelligence.py` (commit `c098491`). |
| 4 | Files modified | `goldbot/live_dashboard.py` (read-only `/api/v1/intelligence/*`), `goldbot/version.py` consumers/config registry; no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Out-of-process worker; provider is optional (`none` default); assessments advisory and expiring; store is append-only with SQLite WAL; no AI import in execution modules. |
| 7 | Database changes | Separate intelligence SQLite store, schema version 1 (append-only assessments). Ledger unchanged. |
| 8 | API changes | `GET /api/v1/intelligence/latest`, `GET /api/v1/intelligence/assessments?limit=`. |
| 9 | UI changes | Rendered in Phase 8 AI Intelligence card with PENDING/NOT CONFIGURED/STALE/DEGRADED states. |
| 10 | Version changes | `intelligence_schema: 1`, `intelligence_database_schema: 1`, `prompt: macro.v1`; model entries remain `null` until configured. |
| 11 | Tests executed | Final full suite (311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests)) covers `tests/test_intelligence.py` (gateway disabled/failure/timeout/budget/circuit, append-only, expiry, API). |
| 12 | Execution-boundary verification | `tests/test_boundaries.py` checks no execution imports in intelligence package; frozen files unchanged. |
| 13 | AI-independence verification | Fault matrix in `tests/test_intelligence.py`: disabled provider, provider error, timeout, budget exhaustion, circuit open, invalid JSON all fail closed to honest state; deterministic modules do not import intelligence. |
| 14 | Security review | API keys read from environment on server only, never serialized; gateway sanitized in governance; loopback-only port 8020; no credentials in assessments. |
| 15 | Performance impact | Optional worker only; dashboard route reads one SQLite row; no benchmark recorded in this pass (**INFERRED**). |
| 16 | Honesty statement | `NOT_CONFIGURED` is the default with no provider; expired assessments never shown as current; no live model call was run in tests (**HUMAN_JUDGMENT**/environment-dependent). |
| 17 | Remaining tasks + gate | Prediction layer entry: append-only assessments + isolation tests green; met. |

---

## Phase 4 — Prediction engine

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Produce probabilistic baseline predictions with no lookahead and honest calibration reporting. |
| 2 | Scope delivered | Softmax baseline from `fusion.combined_score`, `LookaheadError` guard, horizon rows, expiry, offline scoring HIT/MISS/VOID, calibration states, read-only routes. Out: any execution use of predictions. |
| 3 | Files created | `goldbot/prediction/{service,store}.py`, `__init__.py`, `__main__.py`, `tests/test_prediction.py` (commit `33c4497`). |
| 4 | Files modified | `goldbot/live_dashboard.py` (prediction routes); no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Predictions stored immutably with as-of cutoff; no future bars allowed; calibration reported only above minimum resolved samples; no execution coupling. |
| 7 | Database changes | Separate prediction SQLite store, schema version 1; ledger unchanged. |
| 8 | API changes | `GET /api/v1/predictions/latest`, `GET /api/v1/predictions/history?limit=`, `GET /api/v1/predictions/calibration`. |
| 9 | UI changes | Rendered in Phase 8 Predictions card with `INSUFFICIENT_DATA` / `RAW_UNCALIBRATED` labels. |
| 10 | Version changes | `prediction_schema: 1`; `calibration` remains `null` until a real calibration version exists. |
| 11 | Tests executed | Final full suite (311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests)) covers `tests/test_prediction.py` (lookahead rejection, expiry, scoring, insufficient samples, routes). |
| 12 | Execution-boundary verification | Prediction package scanned by `tests/test_boundaries.py`; frozen files unchanged. |
| 13 | AI-independence verification | Prediction service does not import execution modules; deterministic engine never imports prediction; scoring works offline after ledger data is present. |
| 14 | Security review | Read-only API; no model secrets; no account fields returned in prediction payloads. |
| 15 | Performance impact | Small SQLite writes per bar and one-row reads; not benchmarked in this pass (**INFERRED**). |
| 16 | Honesty statement | Calibration is `INSUFFICIENT_DATA` below minimum samples and `RAW_UNCALIBRATED` before statistical calibration; no hit rate is fabricated. |
| 17 | Remaining tasks + gate | Policy layer entry: prediction scoring + expiry + lookahead tests green; met. |

---

## Phase 5 — Advisory policy registry

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Allow advisory parameter changes only through shadow evidence and human-gated promotion. |
| 2 | Scope delivered | Seeded ACTIVE `baseline-1`, SHADOW registration, rejection of execution/risk parameters, shadow evaluation (min 20 samples), human-only promotion, audit events, CLI, dashboard routes. Out: automatic promotion or live parameter mutation. |
| 3 | Files created | `goldbot/policies/{registry.py,__main__.py,__init__.py}`, `tests/test_policies.py` (commit `9affe67`). |
| 4 | Files modified | `goldbot/live_dashboard.py` (policy read routes); no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Policy registry is advisory; execution/risk parameter names are explicitly rejected; promotion actor must be human (AI actors refused); audit trail is append-only. |
| 7 | Database changes | Separate policy SQLite store, schema version 1; ledger unchanged. |
| 8 | API changes | `GET /api/v1/policies`, `GET /api/v1/policies/active`. |
| 9 | UI changes | Rendered in Phase 8 Policy Registry card (active policy, shadow candidates, human approval note). |
| 10 | Version changes | `policy: baseline-1`, `policy_schema: 1`. |
| 11 | Tests executed | Final full suite (311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests)) covers `tests/test_policies.py` (seed, shadow threshold, rejection of execution params, AI actor refused, audit events). |
| 12 | Execution-boundary verification | Policy package scanned by `tests/test_boundaries.py`; no policy module imported by execution; frozen files unchanged. |
| 13 | AI-independence verification | Registry works with no model configured; promotion/enforcement is human-only and advisory; deterministic engine ignores registry. |
| 14 | Security review | No secrets; actor validation; write operations are CLI/human-gated, dashboard is read-only. |
| 15 | Performance impact | Registry reads are single-row SQLite; negligible; not benchmarked (**INFERRED**). |
| 16 | Honesty statement | Shadow candidates never shown as active; min-sample threshold enforced; no automatic promotion. |
| 17 | Remaining tasks + gate | Research layer entry: human-gated promotion tests green; met. |

---

## Phase 6 — Research engine

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Provide reproducible, as-of-filtered analytical research runs with immutable artefacts. |
| 2 | Scope delivered | Deterministic run IDs, as-of cutoffs, fingerprinting, `feature_summary`, `regime_analysis`, `feature_importance`, `walk_forward`, worker heartbeat, CLI, dashboard routes including 404 handling. Out: any execution feedback. |
| 3 | Files created | `goldbot/research/{engine.py,store.py,__main__.py,__init__.py}`, `tests/test_research.py` (commit `c34a1e6`). |
| 4 | Files modified | `goldbot/live_dashboard.py` (research routes); no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Runs are immutable and content-addressed; computations filter to data known at cutoff; small samples explicitly `INSUFFICIENT_DATA`; worker out-of-process. |
| 7 | Database changes | Separate research SQLite store, schema version 1; ledger unchanged. |
| 8 | API changes | `GET /api/v1/research/runs?limit=`, `GET /api/v1/research/runs/{run_id}`. |
| 9 | UI changes | Rendered in Phase 8 Research Engine card (recent runs / honest reason). |
| 10 | Version changes | `research_schema: 1`. |
| 11 | Tests executed | Final full suite (311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests)) covers `tests/test_research.py` (determinism, cutoff, fingerprint, analyses, 404). |
| 12 | Execution-boundary verification | Research package scanned by `tests/test_boundaries.py`; frozen files unchanged. |
| 13 | AI-independence verification | Research uses persisted ledger/snapshot data only; no model/provider dependency; no execution imports. |
| 14 | Security review | Read-only API; no account secrets; run payloads limited to analytical summaries. |
| 15 | Performance impact | Walk-forward can be CPU-heavy when invoked, but runs in a worker/CLI, not dashboard request path; not benchmarked (**INFERRED**). |
| 16 | Honesty statement | Run IDs/fingerprints prove reproducibility; small samples labelled `INSUFFICIENT_DATA`; no claim of out-of-sample profitability. |
| 17 | Remaining tasks + gate | Governance entry: immutable-run and as-of tests green; met. |

---

## Phase 7 — Governance API

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Expose one read-only governance payload that proves authority boundaries and configuration state honestly. |
| 2 | Scope delivered | Authority declaration, sanitized gateway config, kill-switch state, active policy, service health, frozen-surface count, `/api/v1/governance`, tests. Out: any write/control action. |
| 3 | Files created | `goldbot/governance.py`, `tests/test_governance.py` (commit `a7131bd`). |
| 4 | Files modified | `goldbot/live_dashboard.py` (route); `tests/test_boundaries.py` (governance import scan); no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Governance is a pure read model; gateway credentials sanitized; owner is deterministic engine and `ai_can_execute` is always false. |
| 7 | Database changes | None (reads existing stores only). |
| 8 | API changes | `GET /api/v1/governance` (v1 envelope). |
| 9 | UI changes | Rendered in Phase 8 Services & Governance card. |
| 10 | Version changes | None beyond existing registry; no model entries invented. |
| 11 | Tests executed | Final full suite (311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests)) covers `tests/test_governance.py` (authority, sanitization, frozen surface count, service states). |
| 12 | Execution-boundary verification | `test_boundaries.py` scans governance.py for execution imports; frozen files unchanged. |
| 13 | AI-independence verification | Governance works with provider unset and all optional services absent (`NOT_CONFIGURED`/`UNAVAILABLE` states). |
| 14 | Security review | Sanitized config excludes API keys/tokens; read-only endpoint; loopback-only. |
| 15 | Performance impact | Aggregates small JSON/SQLite reads; no benchmark recorded (**INFERRED**). |
| 16 | Honesty statement | AI execute authority is always false; configured model reported only when present; absent services reported as unknown/unavailable. |
| 17 | Remaining tasks + gate | UI phase entry: governance payload shape + authority tests green; met. |

---

## Phase 8 — Quantment UI evolution

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Evolve the live dashboard into the Quantment identity with an intelligence IA, honest states, design tokens, enhanced 3D orb, responsive/a11y improvements. |
| 2 | Scope delivered | QUANTMENT brand; 6-card `#intelSection`; polling of v1 endpoints with honest states; CSS tokens; orb aura/halo/energy/glint/perspective + aria updates; skip link/focus/reduced motion/responsive rules; feedback branding. Out: replacing inline SPA architecture, new execution authority. |
| 3 | Files created | `tests/test_ui.py` (commit `1177b32`). |
| 4 | Files modified | `goldbot/live_dashboard_ui.py` (CSS/HTML/JS/brand/feedback page). `goldbot/live_dashboard.py` not modified for Phase 8 route work beyond earlier v1 routes; no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Keep inline CSS/JS to preserve the existing UI contract tests; no Node/bundler; consume only read-only v1 endpoints; defaults are explicit PENDING. |
| 7 | Database changes | None. |
| 8 | API changes | None new; consumes `/api/v1/intelligence/latest`, `/predictions/latest`, `/predictions/calibration`, `/policies`, `/market/snapshot`, `/research/runs`, `/system/services`, `/governance`, `/deployment`. |
| 9 | UI changes | `/` and `/feedback`: brand/identity, `#intelSection` cards for AI/predictions/policies/coverage/research/services; honest `PENDING`/`UNAVAILABLE`/`NOT CONFIGURED`/`INSUFFICIENT_DATA`; accessible orb labels; responsive breakpoints; skip link. |
| 10 | Version changes | None (application remains `0.2.0`); title/identity updated to Quantment. |
| 11 | Tests executed | `pytest tests/test_ui.py tests/test_live_dashboard.py tests/test_boundaries.py -q` → 48 passed at Phase 8 commit; final full suite 311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests); JS syntax checked with `node --check` on extracted inline scripts (exit 0). |
| 12 | Execution-boundary verification | Existing dashboard contract tests all passed (48); frozen files unchanged; no new controls added to execution paths. |
| 13 | AI-independence verification | UI renders honest defaults with all services absent; seven independent fetch promises each degrade to `UNAVAILABLE`; no AI data required for deterministic panels. |
| 14 | Security review | `innerHTML` not used for API data in new intel code (textContent/DOM nodes); no secrets rendered; CSP updated in Phase 9. |
| 15 | Performance impact | Eight lightweight polls every 15 s plus visibility refresh; no measured first-paint/latency number in this pass (**INFERRED**). |
| 16 | Honesty statement | UI default states are PENDING; H1/D1 stated as unavailable; calibration text explicitly says probabilities are not guarantees; visual review at 360 px / Lighthouse is **HUMAN_JUDGMENT** and not claimed. |
| 17 | Remaining tasks + gate | PWA phase entry: UI contract tests green; met. |

---

## Phase 9 — Mobile + PWA

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Deliver a real installable local PWA with zero sensitive caching and a gated HTTPS path for phone access. |
| 2 | Scope delivered | Manifest, icons (192/512/maskable/apple), service worker (shell-only cache, network-only sensitive paths, offline fallback), `/manifest.webmanifest`, `/sw.js`, `/offline`, `/offline.html`, `/assets/*`, `/favicon.ico` (PNG), CSP updates, install/update UX, mobile bottom navigation (`Overview · Live · Intelligence · Positions · More`, 44 px targets), optional HTTPS+token proxy. Out: unauth LAN exposure/public tunnels. |
| 3 | Files created | `goldbot/web/{manifest.webmanifest,sw.js,offline.html,icon-192.png,icon-512.png,icon-512-maskable.png,apple-touch-icon.png}`, `tools/generate_pwa_icons.py`, `goldbot/pwa_proxy.py`, `tests/test_pwa.py`, `tests/test_pwa_proxy.py`, `docs/deployment/pwa_install.md` (commit `0c32a45`, plus follow-up fixes in Phase 11 commit). |
| 4 | Files modified | `goldbot/live_dashboard.py` (static routes/CSP), `goldbot/live_dashboard_ui.py` (head tags, install/update UI, `registerPwa`); no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Service worker never caches HTML/API/live state; update calls `skipWaiting` only from user action; phone access only via optional TLS+token proxy; LAN bind refused without `--allow-lan` and a >=24-char token; no public tunnels. |
| 7 | Database changes | None. |
| 8 | API changes | Static routes: `/manifest.webmanifest`, `/sw.js`, `/offline`, `/offline.html`, `/assets/{icon-192.png,icon-512.png,icon-512-maskable.png,apple-touch-icon.png}`; `/favicon.ico` now serves PNG. |
| 9 | UI changes | Install button (`beforeinstallprompt`), update banner (`SKIP_WAITING` only on click), service-worker registration, manifest/theme-color/apple meta; offline page states no cached trading data is shown; mobile-only fixed bottom nav with 5 anchors and safe-area padding (added in Phase 11 commit). |
| 10 | Version changes | None; PWA cache name `quantment-shell-v1`. |
| 11 | Tests executed | Phase 9 targeted run `pytest tests/test_pwa.py tests/test_pwa_proxy.py tests/test_live_dashboard.py tests/test_ui.py tests/test_boundaries.py -q` → 58 passed; final full suite 311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests). |
| 12 | Execution-boundary verification | Tests assert worker source excludes `/`, `/feedback`, `/health`, `/api/` from cache; proxy has no execution imports/commands; frozen files unchanged. |
| 13 | AI-independence verification | PWA is static shell only; offline fallback contains no AI or live values; dashboard works without worker registration (catch is non-blocking). |
| 14 | Security review | CSP adds `manifest-src 'self'`, `worker-src 'self'`, `base-uri 'none'`, `form-action 'self'`; SW scope `/`; service worker update explicit; proxy loopback default, LAN gated, token constant-time compare, Secure/HttpOnly/SameSite=Strict cookie, TLS >=1.2, body limit 8 MB. |
| 15 | Performance impact | Shell assets are small (icons ~8–30 KB, SW ~3 KB); no Lighthouse measurement run in this pass (**UNVERIFIED**/manual). |
| 16 | Honesty statement | Lighthouse installability, manual offline drill, 360 px no-scroll check and phone certificate trust are **HUMAN_JUDGMENT** / **UNVERIFIED** (not run in a real browser by the agent). Mobile bottom navigation and 44 px CSS targets are mechanically tested in `tests/test_ui.py`, but real-device layout is not verified. Phone exposure requires auth; only a shared-secret proxy token exists, not per-user auth. |
| 17 | Remaining tasks + gate | Pages phase entry: PWA tests green + sensitive-cache exclusion proven; met. Manual Lighthouse/offline drill remains an owner gate. |

---

## Phase 10 — Sanitized GitHub Pages preview

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Publish a static sanitized project preview that cannot be mistaken for the live app. |
| 2 | Scope delivered | Stdlib builder (`tools/build_public_site.py`), independent verifier (`tools/verify_public_site.py`), static landing/preview/404, version/build JSON, icons, workflow `.github/workflows/github-pages.yml` (build → verify → upload artifact → deploy), deployment status module/API/UI line. Out: GitHub repo/Pages remote verification, screenshots. |
| 3 | Files created | `tools/build_public_site.py`, `tools/verify_public_site.py`, `goldbot/deployment.py`, `tests/test_pages_build.py`, `tests/test_deployment.py`, `.github/workflows/github-pages.yml` (commit `e4cc59c`, renamed/aligned in Phase 11 commit). |
| 4 | Files modified | `goldbot/live_dashboard.py` (`/api/v1/deployment`), `goldbot/live_dashboard_ui.py` (deployment line), `README.md`, `.gitignore` (`dist/`); no frozen file. |
| 5 | Frozen surface | 17/17 unchanged (`docs/evidence/phase11/frozen_hashes.txt`). |
| 6 | Architectural decisions | Bespoke static pages from controlled templates rather than copying live dashboard HTML (avoids leaking account fields and JS API calls); builder refuses repo root/.git; verifier checks filenames and text; `pages.url` stays `null` until a real GitHub API response. |
| 7 | Database changes | None. |
| 8 | API changes | `GET /api/v1/deployment` (read-only three-state payload; `?verify=1` performs a real GitHub API read only when token env is set). |
| 9 | UI changes | Services & Governance card adds `#deploymentLine` with NOT_CONFIGURED/CONFIGURED_UNVERIFIED/VERIFIED and never renders a token. |
| 10 | Version changes | `version.json` in build output carries `preview: true`; `config/version.yaml` `pages.url` remains `null`. |
| 11 | Tests executed | `pytest tests/test_pages_build.py tests/test_deployment.py -q` → 13 passed in final targeted run (includes byte-identical rebuild with fixed `SOURCE_DATE_EPOCH`); `python tools/build_public_site.py --out <tmp>` produced verified files; final full suite 311 tests passed, exit 0 (final full run; includes the reproducibility and mobile bottom-nav tests). |
| 12 | Execution-boundary verification | Public output test asserts no `<script>`, no `/api/`, no `fetch(`/`EventSource`, no execution controls; deployment module has no execution imports; frozen files unchanged. |
| 13 | AI-independence verification | Static build never reads ledger/account/AI stores; works with no model or services. |
| 14 | Security review | Verifier blocks `.env`, `.sqlite`, `.lnk`, `.pem`/`.key`, `account.json`, absolute local paths (`C:\Users`, `AppData`, `PRINT SHOP`), token markers, `/api/`; builder sanitizer double-checks; GitHub token server-side only and never serialized; workflow uses official Pages artifact/deploy actions with minimal permissions. |
| 15 | Performance impact | Build is seconds-scale stdlib IO (no measurement recorded); static site loads no JS and one inline CSS block. |
| 16 | Honesty statement | **UNVERIFIED**: GitHub repo visibility, Pages entitlement, Actions run, live Pages URL (no `gh` auth/API check run). Screenshots and real Pages deploy are not claimed. Manual visual check of published site is **HUMAN_JUDGMENT**. |
| 17 | Remaining tasks + gate | Phase 11 entry: builder/verifier tests green; remote GitHub Pages verification remains owner/UNVERIFIED gate. |

---

## Phase 11 — Hardening, evidence pack, release candidate

| # | Item | Evidence |
|---|---|---|
| 1 | Objective | Harden the local dashboard boundary, prove execution/AI isolation still holds, and produce an honest release-candidate evidence pack. |
| 2 | Scope delivered | `/api/agent/execute` server-side precondition; POST body-size/Content-Length hardening; `/api/v1/deployment`; PWA `/offline`, favicon, update banner, mobile bottom nav; Phase 10 naming/verifier alignment; contracts/README refresh; frozen hash evidence; full-suite record; synthetic local failure-independence drills (`tools/drill_phase11.py`); local performance measurements (`tools/measure_phase11.py`). Out: live MT5/real-agent kill-switch/reconnect drills, browser first-paint/Lighthouse measurements, per-service RSS. |
| 3 | Files created | `docs/evidence/phase-reports.md`, `docs/evidence/phase11/{frozen_hashes.txt,evidence.md,pytest_tail.txt,performance.md,performance.json,drills.md,drills.json}`, `tests/test_execution_precondition.py`, `goldbot/deployment.py`, `tools/verify_public_site.py`, `tools/drill_phase11.py`, `tools/measure_phase11.py`, `tests/test_deployment.py`; bottom-nav test added to `tests/test_ui.py`. |
| 4 | Files modified | `goldbot/live_dashboard.py` (precondition/body limit/static routes), `goldbot/live_dashboard_ui.py` (update banner/deployment), `goldbot/web/sw.js` (SKIP_WAITING message), `docs/contracts.md`, `README.md`, PWA/Pages tests/workflow/script names. No frozen file appears. |
| 5 | Frozen surface | 17/17 SHA-256 unchanged; `docs/evidence/phase11/frozen_hashes.txt` (result `17/17 unchanged`). |
| 6 | Architectural decisions | Server mirrors UI execute preconditions (`ENTER_LONG`, fusion entry candidate, fresh state, no risk halts) and still delegates authoritative broker preflight to guarded `demo-send`; explicit `override` remains the test-only bypass; reject oversized bodies before reading; keep `0.2.0` as release-candidate version rather than claiming 0.3/1.0 without evidence. |
| 7 | Database changes | None in this phase; ledger schema unchanged. |
| 8 | API changes | `/api/agent/execute` now returns HTTP 409 `{code:"precondition_failed", problems:[...]}` when stale/non-actionable/halted (override bypasses except phrase); POST >8 MiB → 413; invalid Content-Length → 400; `/api/v1/deployment` added in Phase 10 alignment. |
| 9 | UI changes | PWA update banner (`#pwaUpdateBanner`/`#pwaUpdateBtn`) applies waiting worker only on user click; `#deploymentLine` shown; `/offline` route and PNG favicon; mobile bottom navigation (`Overview · Live · Intelligence · Positions · More`) with 44 px targets and safe-area padding, hidden on desktop. |
| 10 | Version changes | Application remains `0.2.0`; `pages.url` remains `null`; no git tag created (promotion gates not met). |
| 11 | Tests executed | `.venv\Scripts\python.exe -m pytest -q` → **311 tests passed, exit 0** (final full run; `docs/evidence/phase11/pytest_tail.txt`). Targeted runs: `tests/test_execution_precondition.py tests/test_live_dashboard.py` → 44 passed; `tests/test_pages_build.py tests/test_deployment.py` → 13 passed; `tests/test_ui.py` → 8 passed; `tests/test_boundaries.py` → 4 passed. `python tools/drill_phase11.py` → exit 0; `python tools/measure_phase11.py` → exit 0; extracted inline JS checked with `node --check` (exit 0). |
| 12 | Execution-boundary verification | Frozen hashes 17/17 OK; `tests/test_boundaries.py` full pass in final suite; execute precondition tests prove stale/non-actionable/halted states are rejected before `subprocess`; oversized body rejected before read. |
| 13 | AI-independence verification | Existing fault tests (disabled/error/timeout/budget/circuit) remain in full suite; new code paths have no AI imports; public build and PWA shell work with no model/provider/services. |
| 14 | Security review | Loopback-only server retained; execute requires same-origin JSON + phrase + server precondition; body cap 8 MiB; CSP includes worker/manifest/base-uri/form-action; SW never caches sensitive paths; proxy LAN exposure requires explicit flag + >=24-char token (shared secret only); deployment token server-side only; GitHub workflow uses minimal permissions and no secrets. |
| 15 | Performance impact | Measured current environment (`docs/evidence/phase11/performance.md` / `.json`): `/api/state` 23,188 B, median 253.025 ms, p95 1,345.414 ms; `/api/v1/*` medians 2.3–61.7 ms; SSE first event 23,354 B → estimated 700,620 B/min at 2 s refresh; snapshot capture median 28.965 ms; rendered HTML 214,663 B, render median 0.526 ms. No Phase 0 baseline exists, so deltas are **UNVERIFIED**; per-service RSS and browser first paint were not measured. |
| 16 | Honesty statement | **CONFIRMED (local synthetic only)**: dashboard kept serving after intelligence service was killed; ledger writer appended a decision after dashboard stopped; optional endpoints degraded honestly (`docs/evidence/phase11/drills.md`). **UNVERIFIED/NOT RUN**: live MT5/real-agent kill drills, kill-switch/reconnect drills, disk-full/DB-locked scenarios, GitHub Pages remote deploy/visibility/URL, Lighthouse installability, real-browser 360 px scroll check, phone TLS/CA trust. **HUMAN_JUDGMENT**: manual UI/offline review, human sign-off, promotion gates. None are claimed as passed. |
| 17 | Remaining tasks + gate | Before any promotion claim: run live failure-independence and kill-switch/reconnect drills with evidence, complete Lighthouse/offline/360 px checks, verify GitHub Pages API metadata, then revisit AGENTS.md §8. Real-money trading remains prohibited until all §8 gates are met. |

---

## Post-Phase-11 follow-up addendum

- **Settings UI:** `/settings` now exposes AI integration configuration (provider, base URL, model,
  write-only API key, timeout, retries, daily budget) via loopback-only `/api/v1/ai/settings`; secrets
  stay in gitignored `data/dashboard/ai_settings.json` and are never returned. `/operations` exposes
  read-only deployment/governance/service state. Verified by `tests/test_ai_settings.py` and the
  restarted local server (HTTP 200 for `/`, `/settings`, `/operations`, `/api/v1/ai/settings`).
- **Automatic semantic release:** `.github/workflows/release.yml` + `tools/semantic_release.py`.
  Release run on push `29056d0` succeeded and produced tag/release `v0.3.0`; fix commit `a2b29c2`
  release succeeded and produced `v0.3.1` (Pages stdlib version parser fix).
- **GitHub Pages live:** workflow `github-pages.yml` deployed successfully via Actions artifact;
  https://abelshikanda.github.io/quant/ returns HTTP 200 and `version.json` reports
  `application=0.3.1`, `build.id=20261215T184632Z-a2b29c2`.
- **Final local suite:** 321 tests passed, exit 0 (including new AI settings and semantic release
  tests). Live MT5/real-agent drills, Lighthouse/real-device checks and promotion gates remain
  **NOT RUN / HUMAN_JUDGMENT**.
