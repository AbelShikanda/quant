"""Shared test isolation for owner-local settings/health files."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_ai_local_files(tmp_path, monkeypatch):
    """Never let tests read the owner's real data/dashboard AI settings/health."""
    monkeypatch.setenv("QUANTMENT_AI_SETTINGS_PATH", str(tmp_path / "ai_settings.json"))
    monkeypatch.setenv("QUANTMENT_AI_HEALTH_PATH", str(tmp_path / "ai_health.json"))
    for key in (
        "QUANTMENT_LLM_PROVIDER",
        "QUANTMENT_LLM_BASE_URL",
        "QUANTMENT_LLM_MODEL",
        "QUANTMENT_LLM_API_KEY",
        "QUANTMENT_LLM_TIMEOUT_SECONDS",
        "QUANTMENT_LLM_MAX_RETRIES",
        "QUANTMENT_LLM_DAILY_BUDGET",
    ):
        monkeypatch.delenv(key, raising=False)
