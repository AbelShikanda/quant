"""Phase 9 tests: optional HTTPS/token proxy safety (no live TLS needed)."""

from __future__ import annotations

import pytest

from goldbot import pwa_proxy


def test_loopback_bind_is_allowed_and_lan_bind_is_refused_by_default() -> None:
    pwa_proxy.validate_bind("127.0.0.1", allow_lan=False, token=None)
    pwa_proxy.validate_bind("localhost", allow_lan=False, token=None)
    with pytest.raises(pwa_proxy.ProxyConfigError, match="allow-lan"):
        pwa_proxy.validate_bind("0.0.0.0", allow_lan=False, token=None)
    with pytest.raises(pwa_proxy.ProxyConfigError, match="token"):
        pwa_proxy.validate_bind("0.0.0.0", allow_lan=True, token=None)
    with pytest.raises(pwa_proxy.ProxyConfigError, match="token"):
        pwa_proxy.validate_bind("0.0.0.0", allow_lan=True, token="short")
    pwa_proxy.validate_bind("0.0.0.0", allow_lan=True, token="x" * pwa_proxy.MIN_TOKEN_LENGTH)


def test_token_authorization_accepts_header_cookie_and_query() -> None:
    token = "t" * 32
    assert pwa_proxy.authorize(token=None, headers={}) == (True, None)
    deny, _ = pwa_proxy.authorize(token=token, headers={})
    assert deny is False
    ok, query = pwa_proxy.authorize(token=token, headers={"Authorization": f"Bearer {token}"})
    assert ok is True and query is None
    ok, _ = pwa_proxy.authorize(token=token, headers={"Cookie": f"other=1; {pwa_proxy.COOKIE_NAME}={token}"})
    assert ok is True
    ok, query = pwa_proxy.authorize(token=token, query={"token": [token]}, headers={})
    assert ok is True and query == token
    wrong, _ = pwa_proxy.authorize(token=token, headers={"Authorization": "Bearer nope"})
    assert wrong is False


def test_upstream_must_be_loopback() -> None:
    assert pwa_proxy._Upstream("http://127.0.0.1:8010").port == 8010
    with pytest.raises(pwa_proxy.ProxyConfigError, match="loopback"):
        pwa_proxy._Upstream("http://192.168.1.50:8010")
    with pytest.raises(pwa_proxy.ProxyConfigError, match="http"):
        pwa_proxy._Upstream("https://127.0.0.1:8010")


def test_proxy_module_does_not_grant_trading_authority() -> None:
    source = open(pwa_proxy.__file__, encoding="utf-8").read()
    assert "auto_execute" not in source
    assert "order_send" not in source
    assert "import MetaTrader5" not in source
    assert "goldbot.agent" not in source
    assert "public tunnels are not supported" in source
