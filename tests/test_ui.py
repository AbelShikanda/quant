"""Phase 8 tests: Quantment identity, intelligence IA, honest default states, enhanced orb."""

from __future__ import annotations

from goldbot.live_dashboard_ui import (
    render_feedback_page,
    render_live_trading_page,
    render_operations_page,
    render_page,
    render_setup_page,
)
from goldbot.workspace_ui import render_workspace_page


def test_quantment_identity_and_advisory_boundary_are_rendered() -> None:
    page = render_page({}, refresh_seconds=0)
    assert "GOLD BOT" in page
    assert "QUANTMENT" in page
    assert "AI-Enhanced Quant Intelligence" in page
    intel = render_workspace_page("intelligence")
    assert "ADVISORY / READ ONLY" in intel
    assert "AI CANNOT EXECUTE" in intel
    assert "deterministic engine remains the sole execution authority" in intel
    operations = render_operations_page({})
    assert "AI CANNOT EXECUTE" in operations
    assert "The deterministic engine owns entries, exits, sizing, SL/TP and risk limits." in operations


def test_decision_evidence_labels_live_macro_and_decision_snapshot_separately() -> None:
    page = render_page({}, refresh_seconds=0)
    assert 'id="fundamentalsTiming"' in page
    assert "Decision snapshot as of " in page
    assert "live macro " in page
    assert "<th>Live now</th>" in page
    assert "Gate blocker at last decision" in page
    assert 'id="liveMacroGate"' in page
    assert "snapshot records what the last decision actually saw" in page
    assert 'id="blockerCategories"' in page
    assert "Blocker categories — tracking only" in page
    assert "Tracking only — no gate is changed." in page
    assert 'id="evidenceScores"' in page


def test_display_times_use_browser_local_time_without_changing_utc_storage() -> None:
    page = render_page({}, refresh_seconds=0)
    assert "var localTimeText = function" in page
    assert "var localClock = function" in page
    assert "toLocaleString(undefined, opts)" in page
    live = render_live_trading_page({}, refresh_seconds=0)
    assert 'data-account-field="balance"' in live
    assert 'id="recommendationCard"' in live
    assert 'id="recRequirementsBody"' in live
    assert "Fundamentals score" in live
    assert "Technicals score" in live
    assert live.index('id="managerCard"') < live.index('id="sentimentCard"') < live.index('id="executionStatusCard"')
    assert "Why there is no recommendation yet" in live
    assert 'class="lt-manager-result"' in live
    assert 'class="lt-orb-center"' in live
    assert "Combined score = 0.60 × fundamentals + 0.40 × technicals" in live
    assert "Combined score = 0.55" not in page


def test_quant_intelligence_is_not_embedded_on_overview() -> None:
    page = render_page({}, refresh_seconds=0)
    for node_id in ("intelSection", "intelCard", "predCard", "policyCard", "researchCard", "servicesCard"):
        assert f'id="{node_id}"' not in page
    # Dedicated workspaces own the intelligence surfaces and are linked from the sidebar.
    for href in ("/intelligence", "/predictions", "/research", "/policies", "/ai", "/performance"):
        assert f'href="{href}"' in page
    # The shared client still consumes only the real read-only v1 endpoints for header pills and coverage.
    for endpoint in (
        "/api/v1/intelligence/latest",
        "/api/v1/predictions/latest",
        "/api/v1/predictions/calibration",
        "/api/v1/policies",
        "/api/v1/market/snapshot",
        "/api/v1/research/runs?limit=3",
        "/api/v1/system/services",
        "/api/v1/governance",
        "/api/v1/deployment",
    ):
        assert endpoint in page
    assert "refreshQuantIntel" in page
    assert "INTEL_POLL_MS" in page
    # Operations carries the moved Data Coverage card with honest PENDING defaults.
    operations = render_operations_page({})
    assert 'id="coverageStatus">PENDING<' in operations
    assert 'id="coverageRows"' in operations


def test_workspace_prediction_horizons_use_clear_15m_1h_4h_labels() -> None:
    predictions = render_workspace_page("predictions")
    assert "function wsHorizon" in predictions
    assert "return '15m'" in predictions
    assert "return '1h'" in predictions
    assert "return '4h'" in predictions


def test_honest_state_rendering_never_fabricates_confidence_or_calibration() -> None:
    page = render_page({}, refresh_seconds=0)
    assert "INSUFFICIENT_DATA" in page
    assert "RAW_UNCALIBRATED" in page
    assert "NOT CONFIGURED" in page
    assert "UNAVAILABLE" in page
    assert "without pretending they are calibrated" in page
    predictions = render_workspace_page("predictions")
    assert "never presented as calibrated below the minimum sample size" in predictions
    # No hard-coded probability/confidence values in the server-rendered defaults.
    assert "up 55.0%" not in page
    assert "confidence: 8" not in page


def test_h1_and_d1_are_declared_unavailable_in_the_coverage_card() -> None:
    page = render_operations_page({})
    assert "H1 and D1 are not collected in v1 and always render UNAVAILABLE" in page
    assert "'UNAVAILABLE \\u00b7 not collected in v1'" in page


def test_enhanced_3d_orb_keeps_states_and_adds_depth_layers() -> None:
    page = render_live_trading_page({}, refresh_seconds=0)
    assert 'id="managerOrbWrap"' in page
    assert "orb-aura" in page
    assert "orb-halo" in page
    assert "orb-energy" in page
    assert "orb-glint" in page
    assert "orbEnergyGrad" in page
    assert "perspective(760px)" in page
    assert "wireOrbTilt" in page
    assert "state-enter" in page and "state-halt" in page and "state-notrade" in page and "state-idle" in page
    assert "prefers-reduced-motion" in page


def test_design_tokens_and_responsive_accessibility_rules_exist() -> None:
    page = render_page({}, refresh_seconds=0)
    for token in ("--cq-cyan", "--cq-amber", "--cq-green", "--cq-red", "--cq-purple", "--cq-gold"):
        assert token in page
    assert "skip-link" in page
    assert 'href="#mainWorkspace"' in page
    live = render_live_trading_page({}, refresh_seconds=0)
    assert 'aria-live="polite"' in live
    assert 'aria-label="Agent Terminal"' in live
    assert "@media (max-width:900px)" in page
    assert "@media (max-width:600px)" in page
    assert "focus-visible" in page


def test_mobile_bottom_navigation_has_five_accessible_touch_targets() -> None:
    page = render_page({}, refresh_seconds=0)
    assert 'class="mobile-bottom-nav"' in page
    assert 'aria-label="Mobile navigation"' in page
    order = ["Overview", "Live", "Intelligence", "Positions", "Setup"]
    positions = [page.index(f"<span>{label}</span>") for label in order]
    assert positions == sorted(positions)
    for anchor in ("/", "/live-trading", "/intelligence", "/live-trading#liveTradesCard", "/setup"):
        assert f'href="{anchor}"' in page
    assert 'id="overview"' in page
    setup = render_setup_page({}, refresh_seconds=0)
    assert 'id="accountPanel"' in setup
    assert 'href="/settings"' in render_workspace_page("ai")
    assert "min-height:44px" in page
    assert "padding-bottom:calc(68px + env(safe-area-inset-bottom,0px))" in page
    assert "overflow-x:hidden" in page


def test_modern_shell_hero_and_sidebar_are_rendered() -> None:
    page = render_page({}, refresh_seconds=0)
    assert 'class="cq-sidebar"' in page
    assert 'aria-label="Desk sections"' in page
    for href in (
        "#overview",
        "/live-trading",
        "/setup",
        "/intelligence",
        "/predictions",
        "/research",
        "/policies",
        "/performance",
        "/ai",
        "/operations",
        "/settings",
        "/feedback",
    ):
        assert f'href="{href}"' in page
    from goldbot.live_dashboard_ui import render_settings_page

    settings = render_settings_page()
    assert 'id="headerVersionChip"' not in page
    assert 'id="settingsVersionLine"' in settings
    assert "/api/v1/system/versions" in settings
    assert 'class="header-center"' in page
    for node_id in ("hdrTradingPill", "hdrIntelligencePill", "hdrResearchPill", "headerLastUpdate"):
        assert f'id="{node_id}"' in page
    assert 'class="home-flow overview-flow"' in page
    # Overview stays a glance: trading, setup and reference sections live on their own pages.
    for moved in ("architectureSection", "vitalsSection", "managerCard", "chartCard", "opportunityCard",
                  "liveTradesCard", "evidenceGrid", "terminalSection", "intelSection", "accountPanel", "agentStepsPanel"):
        assert f'id="{moved}"' not in page
    # Live Trading: decision -> action -> record bands.
    live = render_live_trading_page({}, refresh_seconds=0)
    live_order = [
        'id="managerCard"',
        'id="chartCard"',
        'id="opportunityCard"',
        'id="liveTradesCard"',
        'id="evidenceGrid"',
        'id="terminalSection"',
    ]
    assert [live.index(m) for m in live_order] == sorted(live.index(m) for m in live_order)
    # Setup & Preflight: profile -> mission -> account/login -> agent steps.
    setup = render_setup_page({}, refresh_seconds=0)
    setup_order = [
        'id="profilePanel"',
        'id="missionPanel"',
        'id="accountPanel"',
        'id="agentStepsPanel"',
    ]
    assert [setup.index(m) for m in setup_order] == sorted(setup.index(m) for m in setup_order)
    assert "setup-grid" in setup
    # Operations carries the moved architecture, vitals and data coverage sections.
    operations = render_operations_page({})
    assert operations.index('id="architectureSection"') < operations.index('id="vitalsSection"')
    # 9-stage pipeline with advisory AI/prediction stages plus deterministic execution.
    for node_id in ("intelligence", "prediction", "execution"):
        assert f'id="{node_id}"' in operations
    assert 'id="kvIntelligenceStatus"' in operations
    assert 'id="kvPredictionStatus"' in operations
    # Scroll-aware sidebar hide/reveal preserves collapse preference and mobile nav.
    assert "cq-nav-hidden" not in page
    assert "cq-header-hidden" in page
    assert 'html.cq-sidebar-collapsed body{padding-left:76px}' in page
    assert "cqHeaderRevealBtn" in page
    assert "event.clientY <= 26" in page
    assert "html.cq-header-hidden .state-strip" in page
    assert "cq.sidebar.collapsed" in page
    assert "requestAnimationFrame" in page
    assert "passive: true" in page
    assert "prefers-reduced-motion" in page
    assert "setHeaderPill" in page
    assert "setNodeState('intelligence'" in page
    assert "setNodeState('prediction'" in page


def test_settings_page_owns_restart_shutdown_and_kill_switch_controls() -> None:
    from goldbot.live_dashboard_ui import render_settings_page

    settings = render_settings_page()
    for node_id in (
        "serverControlsSection",
        "restartServerBtn",
        "restartModal",
        "restartPhraseInput",
        "confirmRestartBtn",
        "shutdownDashboardBtn",
        "shutdownModal",
        "killSwitchBtn",
        "killSwitchModal",
        "killSwitchPhraseInput",
    ):
        assert f'id="{node_id}"' in settings
    for endpoint in ("/api/server/restart", "/api/server/shutdown", "/api/agent/kill-switch"):
        assert endpoint in settings
    assert "RESTART SERVER" in settings
    assert "FLATTEN AND HALT" in settings
    # Demo override and version/build also live in Settings, not the shared header.
    for node_id in ("demoOverrideCard", "overrideBlocksToggle", "demoOverrideState", "appVersionCard", "settingsVersionLine"):
        assert f'id="{node_id}"' in settings
    assert "goldbot.demoOverride" in settings
    # The controls moved out of the shared header on the other desk pages.
    for page in (
        render_page({}, refresh_seconds=0),
        render_live_trading_page({}, refresh_seconds=0),
        render_setup_page({}, refresh_seconds=0),
        render_operations_page({}),
    ):
        if '<header class="state-strip"' in page:
            header = page.split('<header class="state-strip"', 1)[1].split("</header>", 1)[0]
        else:
            header = page.split('<header class="lt-topbar"', 1)[1].split("</header>", 1)[0]
        assert 'id="killSwitchBtn"' not in header
        assert 'id="shutdownDashboardBtn"' not in header
        assert 'id="headerVersionChip"' not in header
        assert 'id="overrideBlocksToggle"' not in header
        assert '>Settings</a>' not in header


def test_feedback_surface_keeps_its_contract_and_gains_identity() -> None:
    page = render_feedback_page()
    assert "GOLD BOT" in page
    assert "QUANTMENT" in page
    assert 'id="feedbackSection"' in page
    assert 'id="feedbackForm"' in page
    assert 'id="feedbackList"' in page
    assert 'href="/"' in page
    assert "Copy as Markdown" in page
