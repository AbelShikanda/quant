"""Phase 10 tests: read-only deployment status with honest three-state model."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from goldbot import deployment
from goldbot.live_dashboard import make_server


class _Response:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self, *_args) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        return None


def test_no_repository_is_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(deployment.REPO_ENV, raising=False)
    monkeypatch.delenv(deployment.TOKEN_ENV, raising=False)
    payload = deployment.deployment_status()
    assert payload["status"] == "NOT_CONFIGURED"
    assert payload["configured"] is False
    assert payload["url"] is None
    assert payload["verified"] is False


def test_configured_repository_is_unverified_without_api_read() -> None:
    payload = deployment.deployment_status(repo="owner/repo", token=None)
    assert payload["status"] == "CONFIGURED_UNVERIFIED"
    assert payload["url"] is None
    assert payload["verified"] is False
    payload = deployment.deployment_status(repo="owner/repo", token="secret", verify=False)
    # The default read path performs no network call.
    assert payload["status"] == "CONFIGURED_UNVERIFIED"
    assert payload["checked_remotely"] is False


def test_verified_requires_real_api_response_and_never_returns_token() -> None:
    captured = {}

    def opener(request, timeout=0):
        captured["authorization"] = request.get_header("Authorization")
        return _Response({"html_url": "https://owner.github.io/repo/"})

    token = "ghp_test_token_value"
    payload = deployment.deployment_status(
        repo="owner/repo", token=token, verify=True, opener=opener
    )
    assert payload["status"] == "VERIFIED"
    assert payload["verified"] is True
    assert payload["url"] == "https://owner.github.io/repo/"
    assert payload["checked_remotely"] is True
    assert token not in json.dumps(payload)
    assert captured["authorization"] == f"Bearer {token}"


def test_api_404_or_missing_url_stays_unverified() -> None:
    def not_found(request, timeout=0):
        raise urllib.error.HTTPError(request.full_url, 404, "not found", None, None)

    payload = deployment.deployment_status(
        repo="owner/repo", token="x", verify=True, opener=not_found
    )
    assert payload["status"] == "CONFIGURED_UNVERIFIED"
    assert payload["url"] is None
    assert "404" in payload["reason"]

    payload = deployment.deployment_status(
        repo="owner/repo", token="x", verify=True, opener=lambda *a, **k: _Response({})
    )
    assert payload["url"] is None
    assert payload["status"] == "CONFIGURED_UNVERIFIED"


def test_invalid_repo_is_rejected_instead_of_guessed() -> None:
    payload = deployment.deployment_status(repo="https://evil.example/repo", token="x")
    assert payload["status"] == "NOT_CONFIGURED"
    assert payload["repo"] is None


def test_deployment_endpoint_is_read_only_and_honest() -> None:
    from tests.test_live_dashboard import _populate_ledger

    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        ledger = Path(tmp) / "deployment.sqlite"
        _populate_ledger(ledger, finished=False, mode="demo_live")
        server = make_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with urllib.request.urlopen(base + "/api/v1/deployment", timeout=5) as response:
                body = json.loads(response.read().decode("utf-8"))
                assert body["ok"] is True
                payload = body["data"]
                assert payload["read_only"] is True
                assert payload["status"] in {
                    "NOT_CONFIGURED",
                    "CONFIGURED_UNVERIFIED",
                    "VERIFIED",
                }
                assert "token_configured" in payload
                assert "authorization" not in payload
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
