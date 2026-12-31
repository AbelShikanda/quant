"""Tests for the dedicated presentation pages over read-only APIs."""

from __future__ import annotations

import html
import threading
import urllib.request
from pathlib import Path

import pytest

from goldbot.live_dashboard import make_server
from goldbot.workspace_ui import render_workspace_page
from tests.test_live_dashboard import _populate_ledger

PAGES = {
    "intelligence": ("Market Intelligence", "wsIntelStatus", "/api/v1/market/snapshot"),
    "predictions": ("Predictions", "wsPredStatus", "/api/v1/predictions/latest"),
    "research": ("Research Laboratory", "wsResearchStatus", "/api/v1/research/runs"),
    "policies": ("Adaptive Policies", "wsPolicyStatus", "/api/v1/policies"),
    "ai": ("AI & Models", "wsAiState", "/api/v1/ai/settings"),
    "performance": ("Performance & Analytics", "wsPerfStatus", "/api/state"),
}


@pytest.mark.parametrize("kind,expected", PAGES.items())
def test_workspace_pages_are_honest_and_share_the_sidebar(kind: str, expected: tuple[str, str, str]) -> None:
    title, status_id, endpoint = expected
    page = render_workspace_page(kind)
    assert title in html.unescape(page)
    assert f'id="{status_id}"' in page
    assert endpoint in page
    assert 'class="cq-sidebar"' in page
    assert 'id="cqSidebarToggle"' in page
    assert "AI CANNOT EXECUTE" in page
    assert "PENDING" in page or "UNAVAILABLE" in page
    assert "wsVersionChip" in page
    # No hard-coded fake probabilities/confidence values.
    assert "confidence: 8" not in page
    assert "up 55.0%" not in page
    # Unsafe legacy assumption: pages are loopback-only read views.
    assert "MetaTrader5" not in page


def test_intelligence_and_ai_pages_label_missing_sources_honestly() -> None:
    intelligence = render_workspace_page("intelligence")
    assert "H1 / D1 timeframes: UNAVAILABLE" in intelligence
    assert "Real yields, USD index, ETF flows, COT, economic calendar and news feeds" in intelligence
    ai = render_workspace_page("ai")
    assert "AI INTELLIGENCE UNAVAILABLE — DETERMINISTIC ENGINE OPERATIONAL." in ai
    assert "Test AI Connection" in ai
    assert "/api/v1/ai/test-connection" in ai


def test_predictions_research_policies_performance_use_read_only_endpoints() -> None:
    assert "/api/v1/predictions/history?limit=20" in render_workspace_page("predictions")
    assert "/api/v1/research/runs?limit=25" in render_workspace_page("research")
    assert "/api/v1/policies" in render_workspace_page("policies")
    perf = render_workspace_page("performance")
    assert "/api/state" in perf
    assert "UNAVAILABLE" in perf
    assert "static report dashboard" in perf.lower()


def test_readable_fact_views_keep_collapsible_raw_json() -> None:
    intel = render_workspace_page("intelligence")
    assert 'id="wsProvenance"' in intel
    assert 'id="wsProvenanceRaw"' in intel
    assert "<summary>Raw JSON</summary>" in intel
    policies = render_workspace_page("policies")
    assert 'id="wsPolicyParams"' in policies
    assert 'id="wsPolicyMeta"' in policies
    assert 'id="wsPolicyParamsRaw"' in policies
    assert "<summary>Raw policy JSON</summary>" in policies
    ai = render_workspace_page("ai")
    assert 'id="wsGateway"' in ai
    assert 'id="wsGatewayRaw"' in ai
    assert "wsFactsGroups" in ai
    for page in (intel, policies, ai):
        assert "wsHuman" in page
        assert "wsFactCell" in page


def test_workspace_http_routes_return_pages_with_sidebar(tmp_path: Path) -> None:
    ledger = tmp_path / "workspace.sqlite"
    _populate_ledger(ledger, finished=False, mode="demo_live")
    server = make_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        for route, (title, _status, _endpoint) in {
            "/intelligence": PAGES["intelligence"],
            "/predictions": PAGES["predictions"],
            "/research": PAGES["research"],
            "/policies": PAGES["policies"],
            "/ai": PAGES["ai"],
            "/performance": PAGES["performance"],
        }.items():
            with urllib.request.urlopen(base + route, timeout=5) as response:
                assert response.status == 200
                page = response.read().decode("utf-8")
                assert title in html.unescape(page)
                assert 'class="cq-sidebar"' in page
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
