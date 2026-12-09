from __future__ import annotations

from collections import namedtuple

from goldbot.data import MT5DataFeed


class _FakeMT5NoResult:
    def order_check(self, request):
        return None

    def last_error(self):
        return (-10004, "No connection")


class _FakeMT5Result:
    def __init__(self, retcode: int, comment: str) -> None:
        self._retcode = retcode
        self._comment = comment

    def order_check(self, request):
        result = namedtuple("OrderCheckResult", "retcode comment balance")
        return result(retcode=self._retcode, comment=self._comment, balance=1000.0)

    def last_error(self):
        return (0, "ok")


def _feed(mt5) -> MT5DataFeed:
    feed = MT5DataFeed.__new__(MT5DataFeed)
    feed._mt5 = mt5
    return feed


def test_check_order_captures_last_error_when_no_result() -> None:
    result = _feed(_FakeMT5NoResult()).check_order({"action": 1})
    assert result["retcode"] is None
    assert result["no_result"] is True
    assert result["last_error_code"] == -10004
    assert result["last_error_message"] == "No connection"


def test_check_order_converts_a_structured_result() -> None:
    result = _feed(_FakeMT5Result(0, "Done")).check_order({"action": 1})
    assert result["retcode"] == 0
    assert result["comment"] == "Done"
    assert "no_result" not in result
