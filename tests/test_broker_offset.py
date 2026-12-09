from __future__ import annotations

from datetime import datetime, timedelta, timezone

from goldbot.data import detect_broker_utc_offset_minutes


def _utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def test_detects_positive_offset() -> None:
    true_now = _utc(2026, 1, 5, 12, 0)
    server_now = true_now + timedelta(hours=2)  # broker wall time is UTC+2
    assert (
        detect_broker_utc_offset_minutes(
            server_now_utc=server_now, true_now_utc=true_now
        )
        == 120
    )


def test_detects_negative_offset() -> None:
    true_now = _utc(2026, 1, 5, 12, 0)
    server_now = true_now - timedelta(hours=5)
    assert (
        detect_broker_utc_offset_minutes(
            server_now_utc=server_now, true_now_utc=true_now
        )
        == -300
    )


def test_rounds_to_nearest_quarter_hour() -> None:
    true_now = _utc(2026, 1, 5, 12, 0)
    server_now = true_now + timedelta(minutes=117)  # 1h57m -> 2h
    assert (
        detect_broker_utc_offset_minutes(
            server_now_utc=server_now, true_now_utc=true_now
        )
        == 120
    )


def test_stale_tick_is_rejected() -> None:
    true_now = _utc(2026, 1, 5, 12, 0)
    server_now = true_now - timedelta(days=2)  # weekend/stale quote
    assert (
        detect_broker_utc_offset_minutes(
            server_now_utc=server_now, true_now_utc=true_now
        )
        is None
    )
