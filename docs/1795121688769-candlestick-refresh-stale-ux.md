# Candlestick refresh stale-UX design note (#28 follow-up)

**Status:** Historical design note. The refresh control shipped in `e2be813`;
`0f238c8` changed it to render the newest ledger bars so a manual refresh
visibly updates the chart. The separate "Start Agent" shortcut described in the
original draft was not added.

## Confirmed constraints

- The dashboard is read-only. It never connects to MT5 and never fetches bars
  itself. Only the agent writes bars to the ledger.
- The agent loop defaults to `interval_seconds = 15.0` and records M15/H4 bars
  on each healthy iteration, so a running agent usually refreshes the ledger
  chart every 15 seconds.
- The agent catches per-iteration exceptions and keeps running. If bar
  collection keeps failing, the dashboard can show `RUNNING` while the chart
  stays stale. That is an upstream/feed problem, not a dashboard refresh
  problem.

## Final behavior

- `Refresh` in the XAUUSD candlesticks header re-fetches `/api/state` and
  redraws the ledger bars. It does not ask MT5 for new bars.
- `describeChartFreshness` uses a 15-minute threshold. Fresh bars show
  `current`; stale or empty bars show a note telling the operator to start the
  agent.
- `Start Agent` remains the single start control in the dashboard header. A
  duplicate chart-local start button was intentionally not added because it
  would not solve the "agent running but feed failing" case.
- When the agent is running but bars are stale, the honest signal is the Agent
  Terminal / upstream state, not a second start button.

## Why the original draft stopped here

The open question was whether a stale chart with a running agent should hide,
disable, or repurpose a chart-local start button. The final implementation
keeps the header Start Agent control authoritative and surfaces freshness in the
chart note, avoiding two competing start paths.
