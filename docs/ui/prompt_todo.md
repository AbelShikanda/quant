# Quantment prompt checklist audit and remaining TODO

Source: owner-supplied prompt `QUANTMENT — COMPREHENSIVE PLATFORM EVOLUTION` (2026-12-15).
Status labels: **DONE** (code + tests/evidence), **PARTIAL** (some implementation exists,
items missing), **TODO** (not implemented), **UNVERIFIED** (needs live/browser/owner check).

## Prompt section audit

| Prompt section | Status | Done | Remaining TODO |
|---|---|---|---|
| §0 Primary objective | PARTIAL | Deterministic core retained; AI/research/policy/API/PWA/Pages/versioning layers added | Full UI/presentation parity and 12A configuration breadth |
| §1 Preservation / execution boundary / AI independence | DONE | Frozen surface 17/17 hash-pinned; AI optional; gateway fail-closed; boundary tests | Live fault drills remain owner-run |
| §2 Phase 0 reconnaissance docs | DONE | All required docs under `docs/architecture`, `docs/ui`, `docs/deployment`, `docs/versioning` | — |
| §3 Target architecture | PARTIAL | Deterministic core, `goldbot/intelligence`, `goldbot/research`, `goldbot/policies`, gateway, local SQLite stores | Parquet/DuckDB analytical pipeline, continuous scheduler, full policy lifecycle/auto-promotion within limits |
| §4 AI optional + status model | PARTIAL | Gateway disabled/budget/circuit/timeout; honest statuses in UI | Full 12-state model (LOCAL_MODEL_AVAILABLE, READY, RATE_LIMITED, TOKEN_EXHAUSTED, MODEL_UNAVAILABLE, INVALID_RESPONSE, TIMEOUT, DEGRADED) and incident recording |
| §5 Learning/research/adaptation | PARTIAL | Research engine analyses (feature/regime/importance/walk-forward), shadow policy evaluation, audit | 6-hour scheduler, event triggers, full research agent suite, auto promotion/monitoring/rollback workflow, robustness suite |
| §6 UI evolution / design system / orb / 11 nav | PARTIAL | Modern shell: persistent collapsible 11-section sidebar, hero KPI strip, glass surfaces, mobile bottom nav, enhanced orb layers; dedicated pages `/intelligence`, `/predictions`, `/research`, `/policies`, `/performance`, `/ai`, `/operations`, `/settings`, `/feedback` | Pipeline nodes Intelligence+Prediction; 9 orb states + cycle progress; visual QA/screenshots; design token/CSP/static asset extraction |
| §7 Live dashboard IA | PARTIAL | Header controls, version/build chip, hero metrics, deterministic panels, AI/prediction/policy cards, chart, positions, terminal | Service pills/last update header; richer market overview; decision anatomy AI context; chart overlays; position thesis monitoring |
| §8 Market Intelligence page | PARTIAL | Dedicated `/intelligence` page: snapshot market overview, deterministic macro/timeframe/volatility/quality, AI commentary/factors, provenance, explicit unavailable source list | Additional macro/yields/USD/ETF/COT/calendar/news/cross-market data feeds (NOT CONFIGURED in v1 scope) |
| §9 Predictions page | PARTIAL | Dedicated `/predictions` workspace: current horizon table, calibration state, immutable history, honest uncalibrated labels | Scenario visualizations/distributions, accuracy charts, model comparisons |
| §10 Research Laboratory UI | PARTIAL | Dedicated `/research` page with recorded immutable runs and honest missing-scheduler/agent note | Agents, hypothesis/experiment management, scheduling UI |
| §11 Adaptive Policies page | PARTIAL | Dedicated `/policies` page with active policy/parameters, registry table, audit events, immutable risk parameter list | Promotion/rollback/before-after performance UI; automatic evolution workflow |
| §12 AI & Models + §12A full configuration | PARTIAL | `/settings` AI card with provider, base URL, model, write-only key, timeout, retries, daily budget, **Test AI Connection** button; `/operations` sanitized gateway; OpenCode Go settings stored; audit of current state in UI | Multi-provider management, multiple configs, per-task routing, preferred/secondary/local fallbacks, local model discovery, usage/token/cost tracking, global + subordinate AI toggles, config versioning/audit/export-import, provider health checks, model catalogue, full 12A tabbed experience |
| §12B AI configuration acceptance tests | PARTIAL | Key masking/no frontend exposure tests; test-connection outcome tests; config persistence validation | Tests for routing, fallback identity audit, budget exhaustion UI, local inference offline, config version history, export excludes secrets |
| §13 Performance & analytics | PARTIAL | Static report dashboard preserved; dedicated `/performance` page with equity/daily P&L/drawdown/activity from live ledger state and explicit unavailable analytics | Win rate/profit factor/expectancy/Sharpe/Sortino/regime/session/calibration/agreement analytic datasets and charts |
| §14 System Operations & audit | PARTIAL | `/operations` read-only deployment/governance/policy/service status | Full health/incidents/restart/audit trail/workflow history/last cycle/prediction/research backlog |
| §15 PWA & mobile | PARTIAL | Manifest/icons/SW sensitive-path denylist/offline/install+update UX/bottom nav/token HTTPS proxy | Real-device/Lighthouse checks; card-ified tables; dedicated mobile layouts; full offline shell polish; local-CA test |
| §16 Desktop application identity | PARTIAL | Quantment brand in UI/manifest (`Quantment Gold Bot`), PWA icons, launcher docs | Audit/rename actual desktop shortcut + launcher strings if still legacy; exact manifest `name: Quantment` decision; new SVG gold-ingot icon |
| §17 Semantic versioning | PARTIAL/DONE | `config/version.yaml`, version API, auto semantic release workflow, live tags v0.3.0–v0.4.0 | Compatibility checks/rollback bundles; `frontend_build` stamped hash; version metadata in header/report/audit |
| §18 GitHub Pages + automation | PARTIAL/DONE | `github-pages.yml` build→verify→artifact→deploy live at https://abelshikanda.github.io/quant/; sanitizer/verifier; auto dispatch from release | Operations UI workflow history/last deployment from real API; authenticated Pages API metadata; `pages.url` still null in registry |
| §19 Feedback & issues | PARTIAL | Separate SQLite feedback preserved, restyled, sidebar on `/feedback` | Add categories AI Intelligence, Predictions, Research, Adaptive Policy, PWA, UI/UX, Versioning, Deployment |
| §20 Storage | PARTIAL | SQLite separate stores, migrations, atomic writes, UTC timestamps | Parquet/DuckDB analytical layer, backup procedure/verification, FK/index audit |
| §21 API/data contracts | PARTIAL | `/api/v1/system/versions|services`, snapshot, intelligence, predictions, policies, research, governance, deployment, ai settings/test | Missing suggested POST/evaluate/generate/monitor/research-events/incidents/health endpoints and full correlation/schema rejection contract |
| §22 UI/backend integrity | PARTIAL | Honest PENDING/UNAVAILABLE/NOT_CONFIGURED states; no fabricated hero values | Explicit UI→API→DB→calculations mapping doc; freshness per component |
| §23 Security/safety | PARTIAL | Loopback-only server, same-origin JSON checks, key server-side, CSP, SW denylist, public verifier | Auth for LAN proxy/private endpoints, local secret-store/encryption decision, prompt-injection review/audit |
| §24 Phases 0–11 | PARTIAL | All phases have implementation commits/evidence | Full Phase 8 UI deliverables, Phase 10 Operations visibility, Phase 11 live drills/browser/perf validation |
| §25 Testing | PARTIAL | 321+ tests including boundaries, AI faults, predictions, policies, research, PWA, Pages, settings/health; 56 targeted after latest UI/health work | Real browser/mobile tests, routing/fallback tests, more deterministic-continuity end-to-end fault drills |
| §26 Design quality/acceptance | PARTIAL | Dark premium theme, sidebar/hero, orb enhancement, honest states, responsive CSS | Screenshot-driven polish, all pages consistent, complete visual QA, avoid legacy clutter |
| §27 Phase completion report | DONE | `docs/evidence/phase-reports.md`, evidence pack | Update phases after remaining work |
| §28 Final acceptance | NOT MET | Core deterministic + AI advisory independence + settings + releases + live Pages | §8–§14, §12A completeness, real-device/live validation, promotion gates |

## Immediate completed follow-ups (this pass)

- [x] **Test AI Connection** button on `/settings` + `POST /api/v1/ai/test-connection` (harmless structured-output request, bounded timeout, maps auth/rate/timeout/unavailable/model/unsupported outcomes, persists last test status/timestamp without secrets). OpenCode Go connection test now returns **CONNECTION SUCCESSFUL** using the Go base URL `https://opencode.ai/inference/go/openai/v1` and required `x-opencode-session` header; deterministic engine unaffected.
- [x] **Persistent collapsible sidebar** on `/`, `/settings`, `/operations`, `/feedback` with localStorage state, toggle button, icon rail when collapsed; mobile bottom nav remains.
- [x] Sidebar hidden on narrow screens; desktop content reflows when collapsed (76px rail vs 232px expanded).
- [x] Dedicated workspace pages added and wired to existing read-only APIs: `/intelligence`, `/predictions`, `/research`, `/policies`, `/performance`, `/ai`; shared sidebar and active state on all pages.
- [x] Main header version/build chip fed by `/api/v1/system/versions` (shared workspace pages fetch the same).

## Home / Overview redesign (completed in this pass)

- [x] Full-width institutional flow replacing the old three-column Home layout; required section order: Profile → Mission → Account/Login → Agent Steps → Architecture → Execution Vitals → Manager/Decision Anatomy → Chart → Opportunity → Live Positions → Evidence → Agent Terminal → Quant Intelligence.
- [x] Compact command header with brand/version, service status pills (Trading / Intelligence / Research), last update, and the preserved frozen control dock.
- [x] Intelligent desktop sidebar hide-on-scroll / reveal-on-scroll (requestAnimationFrame + passive listeners + hysteresis + left-edge reveal + reduced-motion); content reclaims left padding; mobile bottom nav unchanged; collapse preference preserved.
- [x] Manager/Decision Anatomy split (anatomy left, orb/upstream/cycle right), 9-stage architecture pipeline (Intelligence/Prediction advisory nodes + Execution deterministic), full-width vitals grid, 460px desktop chart read from CSS height, full-width terminal and structured intelligence hierarchy.
- [x] Added POST /api/v1/ai/refresh and **Refresh AI Panels** buttons on /settings and /ai: captures snapshot, initializes policy registry, generates predictions and runs one bounded intelligence worker iteration only when the snapshot is fresh; otherwise reports SKIPPED_NOT_FRESH honestly. Research stays explicit.

## Prioritized next TODO (presentation-first order)

1. **UI presentation pass 2** — dedicated routes/pages matching §6.3/§8–§12: `/intelligence`, `/predictions`, `/research`, `/policies`, `/ai`, `/performance`; shared app shell/sidebar with active state; header version/build/last-update/service pills.
2. **§12A AI Configuration full build** — tabbed sections (Provider Connections, OpenCode Go, Preferred Models, Task Routing, Credentials, Local Models, Fallback, Usage/Budgets, Preferences/toggles, Diagnostics, History); global + subordinate AI toggles; config versioning/audit; fallback identity records.
3. **Orb/pipeline evolution** — 9 real states, cycle progress, Intelligence+Prediction pipeline nodes with distinct deterministic vs AI visual grammar.
4. **Mobile polish** — card-ified tables, touch-friendly layouts, 360 px/200% zoom/browser verification.
5. **AI/models & research UI** — wire existing APIs into polished dedicated pages; add AI performance/calibration/agreement analytics.
6. **Operations & audit** — incidents/audit trail/workflow history/last deployment from GitHub API.
7. **Feedback categories + storage/API hardening** — new categories, backups, auth for LAN/private endpoints, contract tests.
8. **Live validation** — end-to-end intelligence worker assessment, MT5/kill-switch/reconnect drills, Lighthouse/offline/phone tests.

## OpenCode Go integration (resolved)

OpenCode Go uses a Go-specific base URL (`https://opencode.ai/inference/go/openai/v1`), not the pay-as-you-go `/inference/openai/v1` URL. Go also requires a client user agent and a stable `x-opencode-session` header per conversation. Quantment now sends both automatically from `goldbot/intelligence/providers.py`; the saved provider config was corrected and the live Test AI Connection returned `CONNECTION SUCCESSFUL` with structured JSON verified.
