"""Phase 3 tests: advisory intelligence service, gateway fault matrix, strict validation."""

from __future__ import annotations

import json
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from goldbot import snapshot
from goldbot.intelligence import service as intel_service
from goldbot.intelligence.gateway import GatewayConfig, ModelGateway
from goldbot.intelligence.server import make_server as make_intel_server
from goldbot.intelligence.store import default_store_path, fetch_latest, list_assessments
from goldbot.live_dashboard import make_server as make_dashboard_server

GOOD_OUTPUT = json.dumps(
    {
        "summary": "Real yields are the dominant driver; momentum is supportive.",
        "factors": [
            {
                "name": "real_yield_10y",
                "evidence": "falling real yields support gold",
                "direction": "bullish",
                "confidence": 0.62,
                "source_refs": ["DFII10"],
            }
        ],
        "disagreements": ["Dollar strength is a mild headwind."],
        "action": "ENTER_LONG",  # must be dropped: the schema has no execution field
        "order_size": 99.0,
    }
)


def _snapshot_payload(tmp_path: Path, *, now: datetime) -> tuple[Path, dict]:
    from tests.test_live_dashboard import _populate_ledger

    ledger = tmp_path / "ledger.sqlite"
    _populate_ledger(ledger, finished=False, mode="demo_live")
    snap_store = tmp_path / "snapshots.sqlite"
    snapshot.capture_snapshot(ledger, snap_store, now=now)
    payload = snapshot.read_latest_snapshot(snap_store, now=now)
    assert payload["status"] == "ok"
    return snap_store, payload


def _gateway(provider, *, config: GatewayConfig | None = None, clock=None) -> ModelGateway:
    return ModelGateway(config or GatewayConfig(), provider=provider, clock=clock)


def test_ok_assessment_is_validated_stored_and_drops_execution_fields(tmp_path: Path) -> None:
    now = datetime(2026, 12, 15, 13, 32, tzinfo=timezone.utc)
    _, payload = _snapshot_payload(tmp_path, now=now)
    store = tmp_path / "intelligence.sqlite"
    gateway = _gateway(lambda system, prompt: GOOD_OUTPUT, config=GatewayConfig(model="test-model"))

    assessment = intel_service.generate_assessment(
        payload, store_path=store, gateway=gateway, now=now
    )
    assert assessment["status"] == "OK"
    assert assessment["summary"].startswith("Real yields")
    assert assessment["expires_at_utc"] == "2026-12-15T13:45:00+00:00"
    assert assessment["intelligence_schema"] == intel_service.INTELLIGENCE_SCHEMA
    assert assessment["prompt_version"] == "macro.v1"
    assert len(assessment["factors"]) == 1
    factor = assessment["factors"][0]
    assert set(factor) == {"name", "evidence", "direction", "confidence", "source_refs"}
    text = json.dumps(assessment)
    assert "ENTER_LONG" not in text
    assert "order_size" not in text
    assert "99.0" not in text

    latest = intel_service.latest_api_payload(store, now=now + timedelta(seconds=30))
    assert latest["status"] == "ok"
    assert latest["freshness"] == "FRESH"
    assert latest["assessment"]["assessment_id"] == assessment["assessment_id"]

    # Expired assessments are never served as current.
    expired = intel_service.latest_api_payload(store, now=now + timedelta(minutes=20))
    assert expired["status"] == "stale"
    assert expired["freshness"] == "STALE"
    assert "expired" in expired["reason"]

    assert len(list_assessments(store, limit=5)) == 1
    # Append-only: a second generation adds a row, never overwrites.
    intel_service.generate_assessment(payload, store_path=store, gateway=gateway, now=now)
    assert len(list_assessments(store, limit=5)) == 2


def test_invalid_model_output_is_refused_without_fabricated_factors(tmp_path: Path) -> None:
    now = datetime(2026, 12, 15, 13, 32, tzinfo=timezone.utc)
    _, payload = _snapshot_payload(tmp_path, now=now)
    store = tmp_path / "intelligence.sqlite"
    gateway = _gateway(lambda system, prompt: "not json at all", config=GatewayConfig())

    assessment = intel_service.generate_assessment(
        payload, store_path=store, gateway=gateway, now=now
    )
    assert assessment["status"] == "REFUSED"
    assert assessment["factors"] == []
    assert assessment["summary"] is None
    assert "invalid model output" in assessment["reason"]
    latest = intel_service.latest_api_payload(store, now=now)
    assert latest["status"] == "degraded"
    assert latest["assessment"]["factors"] == []


def test_provider_timeout_or_error_degrades_and_never_crashes(tmp_path: Path) -> None:
    now = datetime(2026, 12, 15, 13, 32, tzinfo=timezone.utc)
    _, payload = _snapshot_payload(tmp_path, now=now)
    store = tmp_path / "intelligence.sqlite"

    def boom(system: str, prompt: str) -> str:
        raise TimeoutError("provider timed out")

    gateway = _gateway(
        boom,
        config=GatewayConfig(max_retries=1, circuit_failure_threshold=5),
    )
    assessment = intel_service.generate_assessment(
        payload, store_path=store, gateway=gateway, now=now
    )
    assert assessment["status"] == "DEGRADED"
    assert assessment["factors"] == []
    assert "TimeoutError" in assessment["reason"]


def test_kill_switch_disables_without_calling_provider(tmp_path: Path) -> None:
    now = datetime(2026, 12, 15, 13, 32, tzinfo=timezone.utc)
    _, payload = _snapshot_payload(tmp_path, now=now)
    store = tmp_path / "intelligence.sqlite"
    kill = tmp_path / "intelligence.disabled"
    kill.write_text("disabled", encoding="utf-8")
    calls = {"n": 0}

    def provider(system: str, prompt: str) -> str:
        calls["n"] += 1
        return GOOD_OUTPUT

    gateway = _gateway(provider, config=GatewayConfig(kill_switch_path=kill))
    assessment = intel_service.generate_assessment(
        payload, store_path=store, gateway=gateway, now=now
    )
    assert assessment["status"] == "DISABLED"
    assert calls["n"] == 0
    assert assessment["factors"] == []


def test_budget_exhaustion_and_circuit_breaker(tmp_path: Path) -> None:
    now = datetime(2026, 12, 15, 13, 32, tzinfo=timezone.utc)
    _, payload = _snapshot_payload(tmp_path, now=now)
    store = tmp_path / "intelligence.sqlite"

    budget_gateway = _gateway(
        lambda system, prompt: GOOD_OUTPUT,
        config=GatewayConfig(daily_request_budget=1, max_retries=0),
        clock=lambda: now,
    )
    first = budget_gateway.complete("s", "p")
    assert first["status"] == "OK"
    second = budget_gateway.complete("s", "p")
    assert second["status"] == "BUDGET_EXHAUSTED"
    assessment = intel_service.generate_assessment(
        payload,
        store_path=store,
        gateway=budget_gateway,
        now=now,
    )
    assert assessment["status"] == "BUDGET_EXHAUSTED"

    clock_state = {"now": now}

    def failing(system: str, prompt: str) -> str:
        raise ConnectionError("network down")

    breaker = _gateway(
        failing,
        config=GatewayConfig(
            max_retries=0,
            circuit_failure_threshold=2,
            circuit_cooldown_seconds=60,
        ),
        clock=lambda: clock_state["now"],
    )
    assert breaker.complete("s", "p")["status"] == "ERROR"
    assert breaker.complete("s", "p")["status"] == "ERROR"
    assert breaker.complete("s", "p")["status"] == "CIRCUIT_OPEN"
    clock_state["now"] = now + timedelta(seconds=61)
    assert breaker.complete("s", "p")["status"] == "ERROR"  # circuit half-open after cooldown


def test_unconfigured_gateway_makes_no_call_and_reports_honestly() -> None:
    gateway = ModelGateway(GatewayConfig(provider="none"))
    result = gateway.complete("s", "p")
    assert result["status"] == "NOT_CONFIGURED"
    assert gateway.is_configured() is False


def test_stale_snapshot_is_not_used_for_a_current_assessment(tmp_path: Path) -> None:
    now = datetime(2026, 12, 15, 13, 32, tzinfo=timezone.utc)
    _, payload = _snapshot_payload(tmp_path, now=now)
    payload["freshness"] = "STALE"
    calls = {"n": 0}

    def provider(system: str, prompt: str) -> str:
        calls["n"] += 1
        return GOOD_OUTPUT

    store = tmp_path / "intelligence.sqlite"
    assessment = intel_service.generate_assessment(
        payload,
        store_path=store,
        gateway=_gateway(provider, config=GatewayConfig()),
        now=now,
    )
    assert assessment["status"] == "SKIPPED_STALE"
    assert calls["n"] == 0


def test_worker_writes_health_heartbeat_and_one_ok_assessment(tmp_path: Path) -> None:
    now = datetime(2026, 12, 15, 13, 32, tzinfo=timezone.utc)
    snap_store, _payload = _snapshot_payload(tmp_path, now=now)
    intel_store = tmp_path / "intelligence.sqlite"
    runtime = tmp_path / "runtime" / "services"
    calls = {"n": 0}

    def provider(system: str, prompt: str) -> str:
        calls["n"] += 1
        return GOOD_OUTPUT

    gateway = _gateway(provider, config=GatewayConfig(model="test-model"), clock=lambda: now)
    code = intel_service.run_worker(
        snapshot_store=snap_store,
        intelligence_store=intel_store,
        runtime_dir=runtime,
        gateway=gateway,
        interval_seconds=1.0,
        max_iterations=2,
        now_fn=lambda: now,
    )
    assert code == 0
    assert calls["n"] == 1  # second cycle sees the existing OK assessment for this snapshot
    health = json.loads((runtime / "intelligence.json").read_text(encoding="utf-8"))
    assert health["name"] == "intelligence"
    assert health["status"] == "OK"
    assert health["version"]
    assert fetch_latest(intel_store)["status"] == "OK"


def test_intelligence_http_server_and_dashboard_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now(timezone.utc)
    snap_store, payload = _snapshot_payload(tmp_path, now=now)
    store = tmp_path / "intelligence.sqlite"
    monkeypatch.setenv("QUANTMENT_INTELLIGENCE_STORE", str(store))

    # Dashboard with no intelligence store: honest NOT_CONFIGURED-style unavailable.
    ledger = tmp_path / "dash_ledger.sqlite"
    from tests.test_live_dashboard import _populate_ledger

    _populate_ledger(ledger, finished=False, mode="demo_live")
    dash = make_dashboard_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    dash_thread = threading.Thread(target=dash.serve_forever, daemon=True)
    dash_thread.start()
    try:
        base = f"http://127.0.0.1:{dash.server_address[1]}"
        with urllib.request.urlopen(base + "/api/v1/intelligence/latest", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["api"] == "v1"
            assert data["data"]["status"] == "unavailable"
            assert "NOT_CONFIGURED" in data["data"]["reason"]
    finally:
        dash.shutdown()
        dash.server_close()
        dash_thread.join(timeout=5)

    intel_service.generate_assessment(
        payload,
        store_path=store,
        gateway=_gateway(lambda system, prompt: GOOD_OUTPUT, config=GatewayConfig(model="m")),
        now=now,
    )

    # Standalone intelligence HTTP server (read-only).
    intel = make_intel_server(store_path=store, host="127.0.0.1", port=0)
    thread = threading.Thread(target=intel.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{intel.server_address[1]}"
        with urllib.request.urlopen(base + "/health", timeout=5) as response:
            health = json.loads(response.read().decode("utf-8"))
            assert health["advisory_only"] is True
        with urllib.request.urlopen(base + "/api/v1/intelligence/latest", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["data"]["status"] == "ok"
            assert data["data"]["assessment"]["factors"][0]["name"] == "real_yield_10y"
        with urllib.request.urlopen(base + "/api/v1/intelligence/assessments?limit=5", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["data"]["status"] == "ok"
            assert len(data["data"]["assessments"]) == 1
        request = urllib.request.Request(base + "/api/v1/intelligence/latest", data=b"{}", method="POST")
        request.add_header("Content-Type", "application/json")
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(request, timeout=5)
        assert excinfo.value.code == 405
    finally:
        intel.shutdown()
        intel.server_close()
        thread.join(timeout=5)


def test_intelligence_reads_only_the_snapshot_store_never_the_ledger_source(tmp_path: Path) -> None:
    """The service produces an assessment from snapshot features only."""
    now = datetime(2026, 12, 15, 13, 32, tzinfo=timezone.utc)
    snap_store, payload = _snapshot_payload(tmp_path, now=now)
    assert payload["snapshot"]["features"]["timeframes"]["H1"]["status"] == "UNAVAILABLE"
    prompt = intel_service.build_prompt(payload)
    assert "UNAVAILABLE" in prompt
    assert "account_login" not in prompt
    assert "equity" not in prompt
