from __future__ import annotations

from goldbot.demo import _MAX_ORDER_COMMENT, _order_request


def _request(comment: str) -> dict:
    return _order_request(
        symbol="XAUUSD",
        volume=0.01,
        price=2000.0,
        stop_loss=1990.0,
        take_profit=2010.0,
        deviation_points=20,
        magic=1,
        comment=comment,
        filling_mode=3,
    )


def test_order_request_truncates_overlong_comment() -> None:
    # The historical bug: a 37-char comment made order_check return None with
    # last_error(-2, 'Invalid "comment" argument').
    request = _request("goldbot demo preflight; no order sent")
    assert len(request["comment"]) <= _MAX_ORDER_COMMENT
    assert request["comment"] == "goldbot demo preflight; no ord"


def test_order_request_keeps_short_comment() -> None:
    request = _request("goldbot preflight")
    assert request["comment"] == "goldbot preflight"
