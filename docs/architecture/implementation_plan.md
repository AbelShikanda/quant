# Implementation Plan — Phases 0–11

Phase 0 output. **No source file has been changed.** This document is the execution plan for the
evolution brief: it says what each phase delivers, what it may not touch, how it is verified, and what
must be true before the next phase starts.

Read alongside:

| Document | Why |
|---|---|
| `existing_architecture.md` | as-built topology and module map |
| `risk_boundary_map.md` | the frozen surface + hashes + per-phase verification procedure |
| `integration_map.md` | every endpoint, every subprocess command line, every metric's provenance |
| `database_inventory.md` | stores, schemas, row counts, what may not be disturbed |
| `dependency_map.md` | dependency layers, import boundaries, coupling risk (and §4, the real UI coupling) |
| `current_ui_inventory.md` | what the front-end actually is |
| `proposed_information_architecture.md` | target IA, design system, migration M0–M8 |
| `pwa_architecture.md` | PWA feasibility, CSP work, HTTPS requirement |
| `github_pages_architecture.md` | static public preview, build + verification |
| `versioning_strategy.md` | version registry, compatibility rules, rollout table |

---

## 1. Invariants that apply to every phase

These are not goals; they are preconditions. A phase that violates one is not complete regardless of
what else it delivered.

| # | Invariant | How it is checked every phase |
|---|---|---|
| I1 | **The execution layer is not modified.** No diff to any file in `risk_boundary_map.md` §1. | `git diff --stat` + SHA-256 table compare |
| I2 | **AI is never an execution authority.** No intelligence/prediction/research component has a call site in `agent.py`'s auto-execute branch. | AST import scan + call-graph assertion test |
| I3 | **Determinism survives AI absence.** Bot trades identically with AI unconfigured, unreachable, failing, rate-limited, offline, or returning invalid/late output. | AI-off integration test + fault-injection matrix |
| I4 | **The ledger stays single-writer.** No new component opens it read-write. New stores are separate files. | `mode=ro` assertion + byte-equality test (exists) |
| I5 | **The live dashboard never imports MT5.** All MT5 state arrives via the bot's snapshot. | existing `test_no_mt5_import_in_live_dashboard` |
| I6 | **The dashboard cannot mutate scope or strategy config.** Only the supervisor applies scope changes. | route-table snapshot test + control-endpoint allowlist |
| I7 | **DEMO_ONLY is not widened.** `trade_mode`, `real_money_allowed`, login match, phrase gates unchanged. | hash table + `test_demo`/`test_kill_switch` |
| I8 | **No fabricated data.** Every displayed value carries provenance + freshness, or renders `UNAVAILABLE` / `NOT CONFIGURED` / `STALE` / `PENDING`. | UI empty-state-first tests; schema requires the fields |
| I9 | **Zero paid infrastructure.** No paid data, no paid hosting, no mandatory cloud, no Node build dependency. | dependency audit per phase |
| I10 | **Risk exits stay veto-immune.** Nothing new participates in exit precedence. | `test_exits` + no new imports in `exits.py` |

**Version that ships the foundation (Phase 1): `0.2.0`.** Not `1.0.0` — the existing contracts are not
being declared stable, and `versioning_strategy.md` §1 gives the reasoning. A `1.0.0` tag is a Phase 11
decision, not an automatic one.

---

## 2. Phase map

```
Phase 0  Reconnaissance ──────────────► this document set (gate: human review)
Phase 1  Foundation: version, API v1, schemas, guards
Phase 2  Market snapshot provider (single-writer snapshot, read-only fan-out)
Phase 3  Intelligence service (optional, out-of-process, advisory only)
Phase 4  Prediction engine (probabilistic, calibrated, immutable history)
Phase 5  Adaptive policy registry (shadow-first, cannot touch risk keys)
Phase 6  Research engine (reproducible experiments, offline only)
Phase 7  Model & policy governance (atomic bundles, promotion, rollback)
Phase 8  UI evolution (design system, nav, pages, orb)
Phase 9  Mobile + PWA (manifest, service worker, local HTTPS)
Phase 10 GitHub Pages public preview (static, sanitized, verified)
Phase 11 Hardening, evidence pack, release candidate
```

Dependency edges that cannot be reordered:

- 1 → everything. Version registry and guards must exist before any artefact is persisted.
- 2 → 3, 4, 5, 6. Every optional service needs a stable, cheap snapshot contract.
- 3 → 4. Predictions consume intelligence assessments; they are not the same artefact.
- 3 → 5. A policy may reference intelligence features; without them the registry has nothing to vary.
- 4 → 5. Calibration state is a policy input.
- 6 → 7. Governance promotes what research produced.
- 1, 2 → 8. The UI needs `/api/v1` and the snapshot contract.
- 8 → 9. A service worker cannot be added to an inline-script page; assets must exist first.
- 8, 9 → 10. Pages publishes the public shell of the PWA.
- All → 11.

**Phases 3–7 may run in parallel once Phase 2 is green**, because each is a separate process writing
its own SQLite file. Phases 8–10 are strictly sequential.

---

## 3. Phase 0 — Reconnaissance (complete)

**Objective:** prove what exists before changing anything.

**Deliverables:** the ten documents listed at the top of this file plus
`phase0_report.md`.

**Frozen state:** working tree clean except untracked `docs/` additions; no source file touched;
`pytest` 217 passed; live probe of `127.0.0.1:8010` recorded.

**Exit gate:** human review of this document set. Phase 1 does not start on assumption.

---

## 4. Phase 1 — Foundation: version, API v1, schemas, guards

**Objective:** give the system an identity, a versioned read contract, and mechanical boundaries
before anything new is stored.

### Deliverables

1. `config/version.yaml` — the registry drafted in `versioning_strategy.md` §2, every value present;
   `null` where not yet implemented.
2. `goldbot/version.py` — loads the registry; exposes `application`, `api`, `build`, and a
   `version_tuple()`. `goldbot/__init__.py::__version__` reads from it (or is generated from it).
   Test: `__version__ == config/version.yaml.application == pyproject.toml.project.version`.
3. `GET /api/v1/system/versions` — read-only, returns the registry plus `git` commit and build id.
   Wrapped in a versioned envelope: `{"api": "v1", "data": {...}, "generated_at": ...}`.
4. **Additive** `version` and `build` keys in `/api/state`. Existing keys unchanged. The state payload
   must not grow by more than 1 KB.
5. Schema-migration convention: a `schema_migrations` table (`id`, `applied_at_utc`, `application_version`,
   `checksum`) in each **new** database. The existing trading ledger is *not* migrated — historical rows
   stay exactly as written (`versioning_strategy.md` §5 closing note).
6. **Import-boundary tests** (the enforcement ideas from `risk_boundary_map.md` §4):
   - `test_intelligence_never_imports_execution` — AST scan of every new module for
     `agent|demo|killswitch|ledger` imports.
   - `test_no_new_writer_of_trading_ledger` — only `goldbot/ledger.py` may name the ledger path for
     writing.
   - `test_frozen_files_unchanged` — SHA-256 table from `risk_boundary_map.md` §1, skipped only when
     `--update-frozen-hashes` is passed (and that flag must never appear in CI).
7. **Service health convention** — each optional service writes
   `runtime/services/<name>.json`: `{name, status, pid, started_at_utc, heartbeat_at_utc, version,
   detail}`. Missing file = `NOT CONFIGURED`. Stale heartbeat = `STALE`. Never guessed.
8. **AI-independence harness** — a test that runs `strategy.decide()` with every intelligence/research
   endpoint pointed at a closed port, then asserts the decision object is byte-identical to the
   no-AI baseline for the same snapshot.

### Not in Phase 1
No intelligence service, no prediction, no policy engine, no UI redesign, no new pages.

### Verification
- `pytest` ≥ 217 passed plus the new tests.
- `git diff` contains no frozen path.
- `/api/state` byte size delta < 1 KB; `/api/v1/system/versions` returns within 50 ms.
- `python -m goldbot.cli health` unchanged in output shape.

### Exit gate
Registry loads; version triple agrees; v1 endpoint live; import guards red-then-green (deliberately
introduce a forbidden import, watch the test fail, revert); frozen hashes match.

---

## 5. Phase 2 — Market snapshot provider

**Objective:** replace ad-hoc state assembly with one explicit, cheap, versioned snapshot artefact that
optional services and the UI can consume without touching the ledger or MT5 directly.

### Deliverables

1. `goldbot/snapshot.py` (new, non-trading): builds a **feature snapshot** from the same point-in-time
   inputs the strategy used, and persists one row per M15 cycle to `data/intelligence/snapshots.sqlite`
   (or the existing analytical layer, decided in phase). Fields: `snapshot_id`, `bar_time_utc`,
   `created_at_utc`, `scope_id`, `scope_version`, `manifest_hash`, `feature_schema`, and a JSON
   `features` blob containing only values the strategy already computed.
2. **Read-only fan-out**: `GET /api/v1/market/snapshot` returns the most recent row + `age_seconds` +
   `freshness` (`FRESH|STALE|MISSING`).
3. **No recomputation rule**: the snapshot provider must read what the strategy recorded, not recompute
   indicators. Where a value was never computed, the field is `null` with `reason`, never inferred.
4. Feature-schema versioning: `feature_schema` stamped on every row; a reader with a different schema
   must refuse (`INCOMPATIBLE_SNAPSHOT`) rather than misinterpret.
5. H1/D1 honesty: the feature schema has slots for H1 and D1 context, populated only if
   `data.py::_TIMEFRAMES` gains them. Until then the value is `{"status":"unavailable","reason":"not collected"}`
   and the UI must render `UNAVAILABLE — not collected`. **Do not add H1/D1 collection in this phase**
   — that would touch the frozen `data.py`.

### Verification
- Byte-equality: building a snapshot does not alter ledger bytes.
- Snapshot row count increases by exactly one per simulated M15 cycle (no duplicate rows for one bar).
- `/api/v1/market/snapshot` on an empty store returns `{"status":"unavailable"}`, not `{}`.
- Snapshot build adds < 20 ms to the loop (measured, recorded).

### Exit gate
A snapshot exists for a real bar; every field traces to a persisted source; a missing feature is
`null`+reason; H1/D1 render as UNAVAILABLE end-to-end.

---

## 6. Phase 3 — Intelligence service (advisory only)

**Objective:** add AI *interpretation* as a separate optional process. It reads snapshots, writes
assessments, and has no path to execution.

### Deliverables

1. `quantment_intelligence/` package (or `goldbot/intelligence/`) — a standalone stdlib HTTP service on
   its own loopback port (default 8020), started independently of the agent. If it is not running,
   nothing else changes.
2. **Assessment artefact**: `assessment_id`, `snapshot_id`, `created_at_utc`, `expires_at_utc`,
   `provider`, `model_id`, `prompt_version`, `intelligence_schema`, `summary`, `factors[]`
   (each with `name`, `evidence`, `direction`, `confidence`, `source_refs`), `disagreements[]`,
   `status` (`OK|DEGRADED|REFUSED`).
3. **Model gateway**: single choke point for any provider call. Mandatory: per-call timeout (default 20 s),
   total token/cost budget per day, max retries, circuit breaker, and an explicit **kill switch**
   (`runtime/intelligence.disabled` file or config flag) that makes the service return
   `{"status":"disabled"}` immediately.
4. **Staleness contract**: an assessment older than `expires_at_utc` is never served as current. The API
   returns `STALE` plus the age. Expiry is derived from bar cadence, not guessed per request.
5. **No-execution proof**: the service's import set is `contracts` + `snapshot` + `gateway` + stdlib.
   Enforced by the Phase 1 AST test.
6. `GET /api/v1/intelligence/latest` and `GET /api/v1/intelligence/assessments?...` — bounded page
   sizes, no full-table dumps.

### Failure behaviour (must be demonstrated, not asserted)
| Injected fault | Required result |
|---|---|
| Service not started | `/api/v1/intelligence/latest` → `NOT CONFIGURED`; trading unaffected |
| Timeout | prior assessment retained, marked `STALE`; trading unaffected |
| Budget exhausted | `status: BUDGET_EXHAUSTED`; trading unaffected |
| Invalid JSON from provider | `status: REFUSED`, reason logged; trading unaffected |
| Kill switch on | immediate `disabled`; no outbound network calls |
| Provider returns advice to trade | it is stored as text, never parsed into a decision |

### Exit gate
Fault matrix green; kill switch proven; zero imports from the execution surface; assessment history is
append-only; `pytest` ≥ baseline.

---

## 7. Phase 4 — Prediction engine

**Objective:** produce **probabilistic, calibrated, expiring** predictions with an immutable history and
a scoring loop — separate from intelligence narrative.

### Deliverables

1. `predictions` table: `prediction_id`, `snapshot_id`, `horizon_bars`, `created_at_utc`,
   `expires_at_utc`, `p_up`, `p_down`, `p_flat`, `calibration_id`, `prediction_schema`, `model_id`,
   `status`, `outcome` (`PENDING|HIT|MISS|VOID`), `scored_at_utc`.
2. **Calibration**: reliability bins + Brier score computed from resolved predictions only. Until at
   least N resolved predictions exist, the UI shows `CALIBRATION: INSUFFICIENT DATA (n/m)`.
   **No confidence number is displayed without calibration state and sample size.**
3. **Scoring job** runs offline (CLI), resolves expired predictions against realized bars, writes
   outcomes. Never runs inside the trading loop.
4. **No-lookahead proof**: a test that a prediction for bar *t* uses only data with
   `observed_at <= bar_close(t)`; include at least one revised macro series (per the brief's
   requirement that this test be non-trivial).
5. `GET /api/v1/predictions/latest`, `.../history`, `.../calibration`.
6. Clear visual/label contract for the UI: every prediction response carries `horizon`,
   `calibration_state`, `sample_size`, `expires_at_utc`.

### Exit gate
Predictions resolve and score; calibration renders `INSUFFICIENT DATA` honestly; no-lookahead test
passes on a revised series; expired predictions never render as live.

---

## 8. Phase 5 — Adaptive policy registry (shadow-first)

**Objective:** let policies adapt *presentation-level and evidence-level* parameters — never risk
limits, never exit precedence — with a registry, shadow mode, and an activation gate.

### Deliverables

1. `config/policies/*.yaml` + `data/policies/policies.sqlite` registry: `policy_id`, `schema`,
   `feature_schema`, `created_at_utc`, `status` (`DRAFT|SHADOW|ACTIVE|RETIRED`), `params`,
   `evidence_ref` (experiment id from Phase 6), `approved_by`, `approved_at_utc`.
2. **Protected-key denylist**, enforced at load *and* at write: `risk_per_trade`,
   `daily_loss_halt`, `max_drawdown_halt`, `notional_cap`, `leverage_cap`, `stop_protection`,
   `execution_mode`, `authorization_mode`, `kill_switch`, and every profile/manifest risk value.
   An attempt to set one is a hard error (`PROTECTED_PARAMETER`), logged, and the active policy is kept.
3. **Shadow mode**: a policy can run alongside the active one, producing decisions that are recorded but
   never executed. Side-by-side deltas are visible. Shadow is the only way a policy earns ACTIVE.
4. **Activation gate**: `DRAFT → SHADOW → ACTIVE` requires (a) matching `feature_schema`/`policy_schema`,
   (b) an experiment reference with out-of-sample evidence, (c) explicit human approval recorded,
   (d) atomic activation (old policy fully replaced or nothing changes).
5. **Atomic rollback** to the previous bundle, restoring the complete version tuple.
6. `GET /api/v1/policies/active`, `.../history`, `.../shadow`.

### Hard rule
The policy engine may *not* alter the fusion threshold, overseer verdict, or exit precedence. If a
proposed policy needs that, it is out of scope and must be rejected with a specific reason — the
deterministic core is not a policy surface.

### Exit gate
Protected-key write rejected; shadow deltas visible; activation refuses without evidence/approval;
rollback restores the prior bundle; trading behaviour unchanged while only shadow policies exist.

---

## 9. Phase 6 — Research engine (reproducible, offline)

**Objective:** make experiments reproducible and honest, using the existing backtest/walkforward/paper
modules rather than a parallel implementation.

### Deliverables

1. `experiments` table: `experiment_id`, `created_at_utc`, `hypothesis`, `config_hash`,
   `manifest_hash`, `policy_id`, `feature_schema`, `data_range`, `code_commit`, `status`,
   `metrics_json`, `artifacts_path`, `result` (`PASS|FAIL|INCONCLUSIVE`).
2. **Reproduction command**: `goldbot.cli research reproduce <experiment_id>` re-runs from stored
   config + commit and must reproduce recorded metrics within a stated tolerance, or fail loudly.
3. **Bias controls made visible**: walk-forward folds, out-of-sample window, cost model, and the
   revised-series handling are recorded per experiment, not assumed.
4. **No live coupling**: research runs offline, reads the ledger read-only or a Parquet copy, never
   mutates the active policy, and cannot be triggered from the dashboard.
5. `GET /api/v1/research/summary`, `.../experiments?...` — read-only.

### Exit gate
Two experiments reproduce bit-comparably on metrics; one deliberately mis-specified experiment fails
for the right reason; research never writes the trading ledger; UI shows `INCONCLUSIVE` honestly.

---

## 10. Phase 7 — Model & policy governance

**Objective:** promotion and rollback as an auditable, atomic operation with a full version tuple.

### Deliverables

1. `bundle` concept: `{application, manifest, feature_schema, intelligence_schema, prediction_schema,
   policy, policy_schema, calibration, prompt, model ids}`. Promotion and rollback move the whole tuple.
2. `promotions` table: `promotion_id`, `bundle_before`, `bundle_after`, `evidence_ref`, `approved_by`,
   `created_at_utc`, `outcome`, `rollback_of`.
3. **Preconditions**: evidence reference exists, schema compatibility passes, human approval recorded,
   and a post-promotion smoke check passes before the bundle is marked `ACTIVE`.
4. **Rollback drill**: automated test that promotes a deliberately bad bundle, detects the smoke-check
   failure, and rolls back atomically with the audit row intact.
5. `GET /api/v1/system/bundle` + history.

### Exit gate
Rollback drill passes; no partial bundle state is observable at any instant; audit rows are immutable.

---

## 11. Phase 8 — UI evolution

**Objective:** rebuild the front-end around the design system without changing a single trading control
or its semantics.

Mapping to `proposed_information_architecture.md` §6 (M1–M8). This phase is M1–M6 and M8; M7 is Phase 9.

### Deliverables
1. **M1** — extract `_CSS` / `_APP_JS` to `goldbot/web/` static files, content-hashed URLs,
   `/static/<name>` route with `Cache-Control: immutable`. CSP becomes
   `default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'`.
   The existing page must render identically.
2. **M2** — design tokens (`--gold` separated from `--amber`, type scale floor 11 px, spacing/radius
   scales) and one shared state primitive per state (`LOADING|EMPTY|STALE|UNAVAILABLE|NOT CONFIGURED|PENDING|NOT YET EVALUATED|ERROR`) with an icon, a one-line reason, and a tooltip.
3. **M3** — shell navigation per the 11-section IA; `/live` alias; `/` becomes Overview **only if** Live
   stays reachable at a stable path with identical controls in identical order.
4. **M4** — header carries `QUANTMENT`, version + build, instrument, DEMO badge, three service pills,
   last update, notification centre. Pills read `/api/v1/*` and show `UNAVAILABLE` until the services
   exist.
5. **M5** — new pages exist **empty-state-first**: Intelligence, Predictions, Research, Policies, AI &
   Models, Operations, Settings. Each renders an honest `NOT CONFIGURED`/`UNAVAILABLE` before its
   backend lands.
6. **M6** — wire each page to its real endpoint as the backend phase completes.
7. **M8** — orb upgrade: the 9 brief states driven only by real state, plus cycle progress from
   `last_decision_at` vs bar time. Reduced motion honoured. No invented animation for missing data.
8. **Control-strip freeze**: `AUTO EXECUTE`, `Start Agent`, `Stop Agent`, `KILL SWITCH`, `DEMO OVERRIDE`,
   `Accept & Execute`, `END TRADE`, `RESUME TRADING`, `Shutdown Dashboard` keep their positions relative
   to each other, their confirm phrases, and their payloads. `POST /api/agent/start` must receive an
   **explicit** `auto_execute` value from any new control (never rely on the server default).
9. **Route-table snapshot test**: the set of existing endpoints and their methods cannot change in this
   phase. Additions only.

### Verification
- Visual diff of the Live page: no unintended change.
- All 217+ tests green, especially `test_live_dashboard`.
- New-page tests: with backends down, every panel shows a reason string, no `0`, no `—` used as a
  substitute for `NOT CONFIGURED`.
- Keyboard + reduced-motion + 200 % zoom pass.
- `/api/state` size unchanged (±1 KB) and no new high-frequency channel added.

### Exit gate
Live page behaviour identical; every new page honest about missing data; no control moved or weakened;
assets served from hashed URLs; CSP tightened and verified with the console clean.

---

## 12. Phase 9 — Mobile + PWA

**Objective:** a real, installable PWA — desktop first, phone only with a trusted local certificate.

### Deliverables
1. Responsive redesign per `proposed_information_architecture.md` §7: bottom bar
   (`Overview · Live · Intelligence · Positions · More`), card-ified tables, 44 px touch targets,
   no horizontal scroll at 360 px.
2. `manifest.webmanifest` — name `Quantment`, short name, `start_url: /`, `display: standalone`,
   `theme_color`, `background_color`, icons 192/512/maskable, `scope: /`.
3. `sw.js` — precache the **app shell** only. **Never** cache `/api/state`, `/api/stream`,
   `/api/v1/market/snapshot`, account fields, positions, or PnL. Explicit denylist + a test that
   asserts those URLs are network-only. Offline shell shows a clear `OFFLINE — LIVE DATA UNAVAILABLE`
   state, not stale numbers.
4. `/manifest.webmanifest`, `/sw.js`, `/offline` routes; `favicon.ico` served (currently 204).
5. **HTTPS for phone install**: documented local CA + reverse-proxy path (`pwa_architecture.md`).
   Desktop `127.0.0.1` is already a secure context. **Refuse to serve the PWA over plain HTTP on a LAN
   address** — that is the auth/exposure risk, not a PWA feature.
6. Install + update UX: `beforeinstallprompt` captured, update-available banner that calls
   `skipWaiting` only on user action.

### Verification
- Lighthouse PWA installability: pass on desktop.
- Offline: shell loads, live panels show `OFFLINE`, no cached account data present in DevTools cache
  storage (manually inspected).
- `pytest` includes a test that the service worker source contains no `account`, `login`, `equity`,
  or `/api/state` cache rule.
- 360 px: no horizontal scroll; all controls reachable.

### Exit gate
Installable on desktop; offline shell honest; zero sensitive caching; LAN exposure requires HTTPS +
auth (documented, deliberately not enabled).

---

## 13. Phase 10 — GitHub Pages public preview

**Objective:** publish a static, sanitized preview that cannot be mistaken for the live app.

Per `github_pages_architecture.md`: Actions-artifact deploy (not a `gh-pages` branch), built by a
stdlib Python script, no Node.

### Deliverables
1. `.github/workflows/github-pages.yml` — build → verify → deploy, `permissions: contents: read,
   pages: write, id-token: write`, environment protection, no secrets in the build.
2. `tools/build_public_site.py` — **allowlist-only** copy of static shell, icons, version.json,
   screenshots. Writes `.nojekyll`, `404.html`, rewrites absolute asset paths for the project sub-path.
3. `tools/verify_public_site.py` — fails the build on: any `.sqlite`, `.env`, `account.json`, ledger
   path, macro data, `.lnk`, absolute local path, `C:\Users`, or live `/api` call in the output.
4. `site/version.json` — app version, build id, commit, build timestamp, `"preview": true`.
5. Header on the public site: `PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION`.
6. `goldbot/deployment.py` (new, read-only) + Operations → Deployment panel with three states:
   `NOT_CONFIGURED`, `CONFIGURED_UNVERIFIED`, `VERIFIED`. `VERIFIED` only from a real GitHub API
   response; token stays server-side.

### Verification
- Build runs twice with identical output (reproducible).
- Verifier catches a seeded leak (test fixture with a fake `.env`).
- Pages URL recorded **only** after a verified API read.
- Repo visibility / Pages entitlement: **UNVERIFIED today** — resolve before claiming success.

### Exit gate
Workflow green; verifier proven to block; published site honest about being a preview; no secrets in
the artefact.

---

## 14. Phase 11 — Hardening, evidence pack, release candidate

**Objective:** prove the whole thing holds together, then decide the version.

### Deliverables
1. Full fault matrix re-run: AI disabled, AI failing, budget exhausted, service crashed, network down,
   DB locked, disk full, dashboard down, MT5 disconnected/reconnected.
2. **Failure-independence drills**: kill MT5 → dashboard stays up showing `MT5 DOWN` from snapshot;
   kill dashboard → bot keeps trading and logging; kill intelligence → bot unaffected.
3. Kill-switch and reconnect drills re-run and recorded (these are also promotion-gate items).
4. Evidence pack: `docs/evidence/phase11/` with command lines, outputs, timestamps, hashes.
5. Performance report: `/api/state` size, SSE egress, new endpoint latencies, UI first paint,
   snapshot build cost, memory per service.
6. Documentation refresh: `README.md`, `docs/contracts.md` (fix the stale "no JavaScript" claim),
   `docs/launcher.md`, `AGENTS.md` only if scope genuinely changed (it must not).
7. Release decision: `0.2.0` → `0.3.0`/`1.0.0` argued from evidence, with the version registry updated
   and the git tag created only after the promotion gates are re-read.

### Exit gate
Every invariant green; every drill recorded; no unresolved `BLOCKED` item without an owner; the
promotion gates in `AGENTS.md` §8 are **not** claimed as met unless they are.

---

## 15. The §27 completion report (17 items, every phase)

Every phase ends with this, in the phase's own document, with evidence — not adjectives.

| # | Item | Required content |
|---|---|---|
| 1 | Objective | the phase goal, restated in one sentence |
| 2 | Scope delivered | what is in, and explicitly what is out |
| 3 | Files created | paths + one-line purpose |
| 4 | Files modified | paths + why; *no* frozen path may appear |
| 5 | Frozen surface | hash table re-checked, result per file |
| 6 | Architectural decisions | decision, alternatives rejected, reason |
| 7 | Database changes | new tables/columns, migration id, row counts |
| 8 | API changes | endpoint, method, payload shape, version |
| 9 | UI changes | route, component, state coverage |
| 10 | Version changes | semver + which registry fields changed |
| 11 | Tests executed | exact commands, pass/fail/skip counts, duration |
| 12 | Execution-boundary verification | evidence that I1/I2/I4/I7 held |
| 13 | AI-independence verification | evidence that I3 held (faults injected) |
| 14 | Security review | auth surface, secrets, CSP, exposure, caching |
| 15 | Performance impact | measured numbers vs Phase 0 baseline |
| 16 | Honesty statement | every `UNVERIFIED`/`BLOCKED`/`HUMAN_JUDGMENT` item named |
| 17 | Remaining tasks + gate | what is left, and the next phase's entry condition |

Rules for the report:

- A check that could not run is **BLOCKED**, never PASS.
- A human decision is **HUMAN_JUDGMENT**, never PASS.
- Silence is not evidence. Every claim carries a file, a command, or a number.

---

## 16. Ordering rules and what may be parallelised

| Rule | Consequence |
|---|---|
| Never build a later layer on an unvalidated manifest | Phase 0 gate is mandatory |
| Never persist an artefact before the version registry exists | Phase 1 first, always |
| Never add a UI page before its endpoint contract is fixed | contract → empty state → wiring |
| Never let two phases edit the same file in the same window | one owner per file per phase |
| Never ship a page with mock data "to be wired later" | empty-state-first is the discipline |
| Never promote a policy without an experiment reference | Phase 6 before Phase 7 promotion |

Safe parallelism: Phases 3, 4, 6 (separate processes, separate DBs) may overlap after Phase 2.
Phase 5 needs 3+4. Phase 7 needs 6. Phases 8–10 are sequential. Phase 11 last.

---

## 17. What this plan deliberately does not do

- It does not add a human confirmation step to automated entries. The brief forbids turning AI into an
  approval gate; the existing auto-execute path stays untouched.
- It does not extend the frozen `data.py` to add H1/D1. Missing timeframes stay `UNAVAILABLE`.
- It does not replace the stdlib HTTP server with a framework, or add Node.
- It does not move or rename any existing control-plane endpoint.
- It does not promise the promotion gates. Those are runtime evidence over months, not deliverables.
