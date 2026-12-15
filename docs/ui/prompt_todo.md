# Prompt checklist audit and remaining TODO

Date: 2026-12-15. This audit is based on the repository docs (`docs/architecture/implementation_plan.md`,
`docs/ui/proposed_information_architecture.md`, `docs/deployment/pwa_install.md`, `README.md`) and the
current code. The exact original prompt text is **not** stored in the repo, so item-by-item wording
must be reconciled once the owner resends it. Evidence labels: CONFIRMED / PARTIAL / NOT DONE /
UNVERIFIED.

## Done (confirmed in repo)

- [x] Deterministic XAUUSD core unchanged; frozen execution/risk surface hash-pinned 17/17
  (`tests/test_boundaries.py`, `docs/evidence/phase11/frozen_hashes.txt`).
- [x] Version registry `config/version.yaml`, `/api/v1` envelope, system versions/services, market
  snapshot provider (`goldbot/version.py`, `api_v1.py`, `snapshot.py`).
- [x] Advisory intelligence gateway/store/worker/loopback server, predictions, policy registry,
  research engine, governance (`goldbot/intelligence`, `prediction`, `policies`, `research`,
  `governance.py`).
- [x] Live dashboard `/`, feedback `/feedback`, settings `/settings`, operations `/operations`;
  SSE + polling fallback; loopback-only read-only SQLite ledger access.
- [x] Settings UI for AI integration: provider, base URL, model, write-only API key, timeout,
  retries, daily budget; `/api/v1/ai/settings`; key stored in gitignored
  `data/dashboard/ai_settings.json`, never returned or rendered; env vars override saved values.
- [x] OpenCode Go configured locally: `https://opencode.ai/inference/openai/v1` +
  `deepseek-v4.1-flash` (connectivity test returned HTTP 402 Payment Required — likely account/
  credit entitlement; see TODO).
- [x] Modern dashboard presentation pass 1: sidebar navigation, glass sticky header, hero KPI strip
  (decision/equity/daily P&L/positions/AI/session), card surface system, hierarchy/typography,
  mobile bottom navigation and responsive collapse. All values sourced from persisted state only.
- [x] PWA: manifest, icons, service worker shell-only cache with sensitive-path denylist, `/offline`,
  favicon, install/update UX, local HTTPS/token proxy docs.
- [x] Sanitized static Pages preview + verifier + Actions workflow; live at
  https://abelshikanda.github.io/quant/ and verified `version.json` 0.3.1.
- [x] Automatic conventional-commit semantic release workflow (`.github/workflows/release.yml`,
  `tools/semantic_release.py`); live releases `v0.3.0`, `v0.3.1`.
- [x] Server-side `/api/agent/execute` precondition + request-body cap; local synthetic
  failure-independence drills and performance measurements.
- [x] §27 phase reports and evidence pack under `docs/evidence/`.
- [x] Test suite green at last full run: 321 passed, exit 0 (before the presentation pass; targeted
  tests re-run for UI/settings).

## TODO — remaining prompt/plan items

### A. Prompt reconciliation (blocked on exact list)
- [ ] Owner resend of the original prompt; audit every requested screen, label, visual motif,
  state and interaction line-by-line and update this file.
- [ ] Align design specifics from the resend: exact logo/icon motif (planned angular gold ingot +
  candlestick/probability edge SVG + `.ico`), 9-state orb wording/animation, exact section names,
  colours/typography constraints.

### B. Presentation / UI architecture (plan Phase 8 M1–M8)
- [ ] M1: extract `_CSS`/`_APP_JS` to `goldbot/web/` static files served at content-hashed
  `/static/<name>` with `Cache-Control: immutable`; tighten CSP to `script-src 'self'` (remove
  `unsafe-inline`), set `frontend_build` hash in `config/version.yaml`.
- [ ] M3/M5/M6: full 11-section IA routes (`/live` alias, `/intelligence`, `/predictions`,
  `/research`, `/policies`, `/ai`, `/performance`, `/operations`, `/settings`, `/feedback`,
  overview `/`) — currently consolidated on `/` plus `/settings`, `/operations`, `/feedback`.
- [ ] M4: header version + build id, instrument + DEMO badge, three service pills
  (Trading / Intelligence / Research), last-update time (partially present in panels).
- [ ] M2: single shared state primitive component (`LOADING|EMPTY|STALE|UNAVAILABLE|NOT CONFIGURED|
  PENDING|NOT YET EVALUATED|ERROR`) with icon, reason, tooltip across every panel.
- [ ] M8: orb 9 brief states + cycle progress from last decision vs bar time; verify no invented
  animation when data absent.
- [ ] Mobile tables → definition-list cards; verify no horizontal scroll at 360 px and 200% zoom;
  keyboard traversal and reduced-motion review in a real browser.
- [ ] Visual polish pass 2: inspect actual rendered screenshots at desktop/mobile, refine density,
  contrast, spacing, chart/terminal readability.
- [ ] Route-table snapshot test proving existing endpoint methods unchanged (additions only).

### C. AI integration / OpenCode Go
- [ ] Fix HTTP 402 from `https://opencode.ai/inference/openai/v1` for `deepseek-v4.1-flash`
  (owner: verify OpenCode Go plan/credits or provide a valid API key in `/settings`).
- [ ] Run one intelligence worker assessment end-to-end after the endpoint succeeds; verify stored
  assessment + expiry + dashboard display.
- [ ] Optional: add a "Test connection" button in `/settings` with budget-safe single call.

### D. Deployment / release / evidence
- [ ] `config/version.yaml` `pages.url`/`last_verified_utc` remain `null` because GitHub Pages API
  read returned 404 unauthenticated; verify via authenticated API if desired (live URL itself is
  verified HTTP 200 and `version.json` matches).
- [ ] Update Pages workflow permissions to explicitly include `contents: read` (currently Pages
  write + id-token write).
- [ ] Remove/ignore legacy tracked `Gold Bot Dashboard.lnk` containing an absolute local path
  (cleanup/hygiene) after owner confirmation.

### E. Live validation / promotion gates (owner-run; not claimed)
- [ ] Live MT5-down / real-agent kill drills; kill-switch flatten/halt and reconnect drills.
- [ ] DB-locked / disk-full / network-down fault injection.
- [ ] Lighthouse PWA installability, DevTools offline cache inspection, real phone local-CA TLS test.
- [ ] Per-service process RSS, browser first paint, `/api/state` and SSE long-run measurements.
- [ ] Demo 3 months + 100+ trades + after-cost OOS evidence + drawdown compliance + human sign-off
  before any real-money claim.
