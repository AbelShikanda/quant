"""Phase 8 tests: Quantment identity, intelligence IA, honest default states, enhanced orb."""

from __future__ import annotations

from goldbot.live_dashboard_ui import render_feedback_page, render_page


def test_quantment_identity_and_advisory_boundary_are_rendered() -> None:
    page = render_page({}, refresh_seconds=0)
    assert "GOLD BOT" in page
    assert "QUANTMENT" in page
    assert "AI-Enhanced Quant Intelligence" in page
    assert "ADVISORY ONLY" in page
    assert "AI CANNOT EXECUTE" in page
    assert "deterministic engine remains the sole execution authority" in page
    assert "can never place, block, size or exit a trade" in page


def test_intelligence_section_has_honest_default_states_and_live_endpoints() -> None:
    page = render_page({}, refresh_seconds=0)
    for node_id in (
        "intelSection",
        "intelHeading",
        "intelCard",
        "intelStatus",
        "intelSummary",
        "intelMeta",
        "predCard",
        "predRows",
        "predCalibration",
        "policyCard",
        "policyActive",
        "coverageCard",
        "coverageRows",
        "researchCard",
        "researchRuns",
        "servicesCard",
        "servicesList",
        "governanceLine",
        "deploymentLine",
        "intelFreshnessChip",
        "authorityChip",
    ):
        assert f'id="{node_id}"' in page
    # Before any fetch completes the page shows PENDING, never invented values.
    assert 'id="intelStatus">PENDING<' in page
    assert 'id="predStatus">PENDING<' in page
    assert 'id="policyStatus">PENDING<' in page
    assert 'id="coverageStatus">PENDING<' in page
    assert 'id="researchStatus">PENDING<' in page
    assert 'id="servicesStatus">PENDING<' in page
    assert "No assessment loaded; nothing is assumed." in page
    assert "PENDING — calibration state not loaded." in page
    # The UI consumes only the real read-only v1 endpoints.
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


def test_honest_state_rendering_never_fabricates_confidence_or_calibration() -> None:
    page = render_page({}, refresh_seconds=0)
    assert "INSUFFICIENT_DATA" in page
    assert "RAW_UNCALIBRATED" in page
    assert "NOT CONFIGURED" in page
    assert "UNAVAILABLE" in page
    assert "never a guarantee" in page
    assert "without pretending they are calibrated" in page
    # No hard-coded probability/confidence values in the server-rendered defaults.
    assert 'id="predRows"' in page
    assert "up 55.0%" not in page
    assert "confidence: 8" not in page


def test_h1_and_d1_are_declared_unavailable_in_the_coverage_card() -> None:
    page = render_page({}, refresh_seconds=0)
    assert "H1 and D1 are not collected in v1 and always render UNAVAILABLE" in page
    assert "'UNAVAILABLE \\u00b7 not collected in v1'" in page


def test_enhanced_3d_orb_keeps_states_and_adds_depth_layers() -> None:
    page = render_page({}, refresh_seconds=0)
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
    assert 'href="#intelSection"' in page
    assert 'aria-live="polite"' in page
    assert 'aria-labelledby="intelHeading"' in page
    assert "@media (max-width:900px)" in page
    assert "@media (max-width:600px)" in page
    assert "focus-visible" in page


def test_mobile_bottom_navigation_has_five_accessible_touch_targets() -> None:
    page = render_page({}, refresh_seconds=0)
    assert 'class="mobile-bottom-nav"' in page
    assert 'aria-label="Mobile navigation"' in page
    order = ["Overview", "Live", "Intelligence", "Positions", "More"]
    positions = [page.index(f"<span>{label}</span>") for label in order]
    assert positions == sorted(positions)
    for anchor in ("#overview", "#chartCard", "#intelSection", "#liveTradesCard", "/settings"):
        assert f'href="{anchor}"' in page
    assert 'id="overview"' in page
    assert 'id="accountPanel"' in page
    assert 'href="/settings"' in page
    assert "Open AI integration settings" in page
    assert "min-height:44px" in page
    assert "padding-bottom:calc(68px + env(safe-area-inset-bottom,0px))" in page
    assert "overflow-x:hidden" in page


def test_modern_shell_hero_and_sidebar_are_rendered() -> None:
    page = render_page({}, refresh_seconds=0)
    assert 'class="cq-sidebar"' in page
    assert 'aria-label="Desk sections"' in page
    for href in (
        "#overview",
        "#chartCard",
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
    assert 'id="headerVersionChip"' in page
    assert "/api/v1/system/versions" in page
    assert 'class="header-center"' in page
    for node_id in ("hdrTradingPill", "hdrIntelligencePill", "hdrResearchPill", "headerLastUpdate"):
        assert f'id="{node_id}"' in page
    assert 'class="home-flow"' in page
    assert "setup-grid" in page
    # Required full-width Home order: profile → mission → login → steps → architecture →
    # vitals → manager → chart → opportunity → positions → evidence → terminal → intelligence.
    required_order = [
        'id="profilePanel"',
        'id="missionPanel"',
        'id="accountPanel"',
        'id="agentStepsPanel"',
        'id="architectureSection"',
        'id="vitalsSection"',
        'id="managerCard"',
        'id="chartCard"',
        'id="opportunityCard"',
        'id="liveTradesCard"',
        'id="evidenceGrid"',
        'id="terminalSection"',
        'id="intelSection"',
    ]
    positions = [page.index(marker) for marker in required_order]
    assert positions == sorted(positions)
    # 9-stage pipeline with advisory AI/prediction stages plus deterministic execution.
    for node_id in ("intelligence", "prediction", "execution"):
        assert f'id="{node_id}"' in page
    assert 'id="kvIntelligenceStatus"' in page
    assert 'id="kvPredictionStatus"' in page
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


def test_feedback_surface_keeps_its_contract_and_gains_identity() -> None:
    page = render_feedback_page()
    assert "GOLD BOT" in page
    assert "QUANTMENT" in page
    assert 'id="feedbackSection"' in page
    assert 'id="feedbackForm"' in page
    assert 'id="feedbackList"' in page
    assert 'href="/"' in page
    assert "Copy as Markdown" in page
