# Current UI Inventory

Phase 0 reconnaissance. The entire front-end lives in `goldbot/live_dashboard_ui.py` (180,671 bytes)
as three Python strings: `_CSS` (line 2271), `_APP_JS` (184), `_FEEDBACK_JS` (1980), plus
`_JS_HELPERS` (35) and two renderers, `render_page` (2780) and `render_feedback_page` (3252).
Nothing is served from disk; there are no static assets, no fonts, no images, no icon files.

---

## 1. Surfaces

| Surface | Route | Renderer | Purpose |
|---|---|---|---|
| Live Dashboard | `/`, `/index.html` | `render_page` | the operator desk |
| Feedback & Issues | `/feedback` | `render_feedback_page` | local issue tracker |
| Static Report | offline file | `goldbot/dashboard.py::build_dashboard` | backtest/replay report |
| Error page | any exception | inline string | `dashboard-live error: …` |

---

## 2. Live dashboard layout (top → bottom)

1. **`conn-banner`** — fixed top bar, red, shown only when the SSE stream and polling both fail
   (`connBannerText`: *"Dashboard server unreachable — this page is stale. The bot may still be
   running."*).
2. **`header.state-strip`** (sticky, z-index 5)
   - brand: gradient `.logo` + `GOLD BOT` + `Quantamental Agentic Desk · FBS-Demo XAUUSD`
   - controls: `AUTO EXECUTE` toggle (default **on**), `Start Agent`, `Stop Agent`, `KILL SWITCH`,
     `Shutdown Dashboard`, `Feedback` link, `DEMO OVERRIDE` toggle, notification bell + dropdown.
3. **Banners**: `overrideBanner` (DEMO OVERRIDE ACTIVE), `haltBanner` (halt armed + `RESUME TRADING`).
4. **`top-panel-row`** (2 columns, collapses at ≤1180px):
   - `profile-panel` — collapsible; profile select (`micro_50`/`micro_100`/`standard_1k`),
     spec rows, "you select / you forgo" comparison, risk warning.
   - `mission-panel` — collapsible; 7 promotion gates with per-gate progress bars, states
     `passed / in_progress / partial / synthetic_only / insufficient_data / unproven / failing /
     not_started / blocked`.
5. **`account-panel`** — expected demo login + broker UTC offset, `Save account`.
6. **`agent-steps`** — 6 step dots: Spawn agent → MT5 connection → Demo account → Macro fresh →
   Strategy decision → Order authorization.
7. **`main.layout`** — CSS grid `330px 1fr 370px`, collapses to one column at ≤1100px:
   - **Left `node-panel`** — "Agent Architecture" pipeline SVG (cyan→purple→gold gradient) with 6
     `.card` nodes: MT5 XAUUSD, Fundamental Agent, Technical Agent, Fusion Engine, Overseer, Risk
     Engine. Below: **Execution vitals** in 4 groups (Gates / Vitals / Evidence / Ledger).
   - **Center** — `manager-card` (animated 3D orb + `MANAGER` label + decision + status),
     `upstream-line` (live/stale/idle dot + frame count), `anatomy` (Decision anatomy: Fundamental
     0.55, Technical 0.40, "The call", blocked-by), `opportunity-card` (score, meta, Review
     Evidence / Decline / Accept & Execute), `chart-card` (canvas candlesticks + badges + Refresh),
     `live-trades-card` (open positions + `END TRADE`), `evidence-grid` (recent decisions/orders/
     positions/equity/aggregate).
   - **Right `terminal-panel`** — status rail chips (Mode, Profile, BOT, MT5, RISK), agent terminal
     `<pre>` (300 lines), Copy logs.
8. **`footer`** — read-only disclaimer.
9. **Dialogs** (`<dialog>`): `evidenceDrawer`, `executeModal` (SHRASE `SEND DEMO ORDER`),
   `declineModal`, `shutdownModal`, `closeTradeModal` (`END TRADE`), `killSwitchModal`
   (`FLATTEN AND HALT`), `clearHaltModal` (`RESUME TRADING`).
10. **`toast`** — bottom-right success/warn toast.
11. Hidden `#appState[data-state]` carries the initial state JSON.

---

## 3. Design system as it exists

```css
:root{
  color-scheme: dark;
  --bg:#000; --surface:#0a0a0a; --panel:#111; --panel2:#161616; --border:#222;
  --text:#e5e7eb; --muted:#9ca3af;
  --cyan:#22d3ee; --amber:#fbbf24; --green:#22c55e; --red:#ef4444;
  --purple:#a855f7; --gold:#fbbf24;
}
body{ font:13px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; padding:18px }
```

- **Palette is exactly the palette the brief asks to keep** (near-black, cyan, amber, green, red,
  purple, gold). `--gold` and `--amber` are currently the *same* value.
- **Radius scale:** 4 / 6 / 7 / 8 / 10 / 12 / 14 px, used ad hoc.
- **Spacing:** no scale — 2/4/6/8/10/12/14/18 px chosen per rule.
- **Font sizes:** heavily 9–11 px for labels (`.chip-label` 10px, `.gate-metrics dt` 9px,
  `.vitals-group` 9px, `.mission-stage-badge` 9px). This is the single most likely readability
  complaint on laptop and mobile.
- **Elevation:** mostly `border:1px solid #222` + occasional `box-shadow` glow. Glow is used both for
  state and decoration.
- **Buttons:** `.btn`, `.btn-primary`, `.btn-secondary`, `.btn-ghost`, `.btn-danger`,
  `.btn-execute`, `.btn-kill-switch`, `.btn-small` — heights 8/6 px padding, no shared min-height.
- **Inputs:** `.field input/textarea` 10px padding; focus ring = 1px gold outline.
- **Badges/chips:** `.chip`, `.badge`, `.mission-stage-badge`, `.gate-status`.
- **Empty/loading/error states:** present but inconsistent — `.muted` paragraphs
  ("No open positions.", "—", "WAITING FOR BARS"), plus the connection banner. There is no shared
  `EMPTY / STALE / UNAVAILABLE / PENDING` visual primitive.

## 4. Responsive behaviour (honest assessment)

Only three breakpoints exist: **1180px**, **1100px**, **760px** (plus 2776 for the feedback grid).

| Width | Behaviour |
|---|---|
| >1180 | 3-column layout; top panels side by side |
| 1100–1180 | top panels stack; main layout still 3 columns |
| ≤1100 | `.layout` → 1 column; `.node-grid` → 2 columns; opportunity body → 1 column |
| ≤760 | account form → 1 column; profile body → 1 column |

**This is a shrink-to-fit desktop layout, not a mobile design.** On a 390 px phone the header wraps
into a tall block of controls, the vitals panel is a long list, the terminal `<pre>` consumes a
screen, and the 3-column grid has already collapsed into one very long scroll. There is no bottom
navigation, no drawer, no card-ification of tables, no touch-target sizing, and the 230 px orb plus
canvas chart dominate the first screen.

## 5. Motion and the orb

- **Orb:** inline SVG with three dashed rings, `sonar` pings, `orb-body` radial gradient, gloss
  ellipse, `sonarBreath` 2.6 s, `sonarPing` 2.6 s, `spinSlow`/`spinReverse` ring rotation,
  `coreEcho`, `glossEcho`, `breathe`. Tilt follows pointer (`wireOrbTilt`). `--orb-spin-duration`
  and `--orb-spin-dir` are driven by real state (decision score sign, `ui:550-553`).
- **States implemented:** `state-enter` (green), `state-notrade` (amber), `state-halt` (red),
  `state-idle` (purple), plus `beat` animation on new ledger events. Text status is binary:
  `THINKING` while `agent.running`, otherwise `IDLE` (`ui:1012`).
- **Reduced motion:** honoured. `reduceMotion` flag at `ui:939` and four
  `@media (prefers-reduced-motion: reduce)` blocks (`2535`, `2594`, `2720`, `2721`).
- **Other animations:** `connPulse`, `conflictFlash`, `blockerPulse`, `exitPulse`, `bellShake`,
  `lineIn`, `readyPulse`, `orbToast` queue.

**Honest gap vs the brief:** the orb has 4 visual states, not the 9 the brief lists
(THINKING / ANALYSING / IDLE / SUPPORTIVE / CAUTION / NO_TRADE / ENTER_LONG / HALTED / DEGRADED).
The pipeline has 6 nodes and no Intelligence/Prediction stage, no per-stage freshness, and no
deterministic-vs-AI visual distinction (there is no AI to distinguish yet).

## 6. JavaScript inventory (what the page actually does)

`_APP_JS` ≈ 1,800 lines, vanilla ES5-ish, no modules, no build step.

| Area | Functions |
|---|---|
| transport | `postJson`, `getJson`, `connectStream`, `startPolling`, `stopPolling`, `scheduleStreamReconnect`, `checkConnectionHealth`, `markConnOk`, `markConnLost`, `setConnBanner` |
| state→DOM | `updateState` (monolith, ~200 lines), `renderSteps`, `renderProfileSpec`, `renderMission`, `renderExecAnatomy`, `renderExecQuality`, `renderLiveTrades`, `renderPositionAggregate`, `renderEvidencePositions`, `renderTraceHtml`, `renderUpstream` |
| orb | `diffOrbEvents`, `orbToast`, `pumpOrbToast`, `wireOrbTilt`, `setNodeState`, `setStep` |
| chart | `drawChart`, `describeChartFreshness`, `setChartRefreshNote`, `fmtUtcClock` |
| actions | `setButtonState`, `autoExecutePreference`, `syncAutoExecuteUi`, `setAccountStatus`, `renderAccountSettings`, `downloadJson`, `fallbackCopyText`, `flashCopyButton`, `closeDialog` |
| feedback (separate bundle) | `loadFeedback`, `renderFeedbackList`, `renderFeedbackItem`, `collectFeedbackPayload`, `uploadFeedbackFile`, `renderFeedbackAttachments`, `feedbackQuery`, `renderFeedbackCounts` |
| notifications | `renderNotifications`, `notifyRow`, `wireNotificationBell`, `closeDropdown` |

State is a single global (`previousRenderState`) diffed each frame.

## 7. Accessibility — current state

| Item | Status |
|---|---|
| `lang="en"`, viewport meta | present |
| Semantic landmarks | `<header role="banner">`, `<main>`, `<footer>` — but no `<nav>`, no `<h1>` hierarchy beyond the brand |
| Dialog semantics | native `<dialog>` + `aria-label` on close buttons — good |
| Live regions | `connBanner` `aria-live="assertive"`, `orbToast` `role="status"` — good |
| Focus visibility | `:focus-visible` on toggles, gates, bell — partial (not on all `.btn`) |
| Keyboard nav | tables/dialogs reachable; no skip-link; no focus trap beyond native dialog |
| Contrast | `#9ca3af` on `#000` ≈ 7.6:1 (fine); 9–10 px muted labels are the real problem (size, not contrast) |
| Reduced motion | honoured |
| Alt text / icon labels | orb labelled "current manager decision"; chart canvas labelled "Price chart" but has no text alternative |
| Form labels | `.field > span` + input pairs, but not `for`/`id` bound |

## 8. Missing capabilities versus the brief (measured, not guessed)

| Brief requirement | Current reality |
|---|---|
| Navigation across 11 sections | none — single page |
| Semantic version + build id in header | none anywhere in UI |
| Instrument selector | none (XAUUSD hard-coded in copy) |
| Intelligence / research / model status in header | none |
| Market overview (bid/ask/spread/session/ATR/H1/H4/D1) | bid/ask only inside `upstream`; ATR in anatomy; **no H1, no D1 in the data layer at all** |
| AI panel, predictions, scenarios | none |
| Research Lab, Adaptive Policies, AI Ops, System Ops pages | none |
| PWA manifest / service worker / icons / install prompt | none (`/favicon.ico` returns **204 No Content**) |
| Offline shell | none |
| Versioned static assets | none (no assets) |
| Mobile-specific layouts | none |
| Feedback categories for AI/Predictions/Research/PWA/UI/Versioning/Deployment | none (`bug/improvement/feature/task/question`) |
| Charts: H1/H4/D1, entry/stop/target lines, ATR/EMA overlays, event markers | M15 canvas only; no overlays drawn except candles |
