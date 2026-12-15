"""Phase 9 tests: installable PWA shell, offline safety, icon/manifest integrity."""

from __future__ import annotations

import json
import struct
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from goldbot import live_dashboard
from goldbot.live_dashboard import make_server as make_dashboard_server
from goldbot.live_dashboard_ui import render_page

WEB = Path(live_dashboard.__file__).resolve().parent / "web"


def test_manifest_is_installable_and_uses_real_icons() -> None:
    manifest = json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"] == "Quantment Gold Bot"
    assert manifest["short_name"] == "Quantment"
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    assert manifest["theme_color"] == "#05070c"
    assert manifest["background_color"] == "#05070c"
    icons = manifest["icons"]
    assert {(icon["src"], icon["sizes"], icon["purpose"]) for icon in icons} >= {
        ("/assets/icon-192.png", "192x192", "any"),
        ("/assets/icon-512.png", "512x512", "any"),
        ("/assets/icon-512-maskable.png", "512x512", "maskable"),
    }
    for icon in icons:
        assert icon["type"] == "image/png"
        assert (WEB / Path(icon["src"]).name).exists()


def _png_size(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", raw[16:24])
    return width, height


def test_icons_have_expected_pixel_dimensions() -> None:
    assert _png_size(WEB / "icon-192.png") == (192, 192)
    assert _png_size(WEB / "icon-512.png") == (512, 512)
    assert _png_size(WEB / "icon-512-maskable.png") == (512, 512)
    assert _png_size(WEB / "apple-touch-icon.png") == (180, 180)


def test_service_worker_never_caches_sensitive_or_live_state() -> None:
    source = (WEB / "sw.js").read_text(encoding="utf-8")
    assert "SHELL_ASSETS" in source
    assert "'/offline.html'" in source
    assert "skipWaiting" in source
    assert "clients.claim" in source
    # API, health, feedback and dashboard HTML are excluded from any cache write.
    assert "isSensitivePath" in source
    assert "url.pathname === '/'" in source
    assert "url.pathname === '/feedback'" in source
    assert "url.pathname === '/health'" in source
    assert "url.pathname.indexOf('/api/')" in source
    assert "fetch(request)" in source
    assert "caches.match('/offline.html')" in source
    assert "event.data.type === 'SKIP_WAITING'" in source
    # Shell precache must not include live HTML or API routes.
    shell_block = source.split("const SHELL_ASSETS = [", 1)[1].split("];", 1)[0]
    assert "'/'" not in shell_block
    assert "/api/" not in shell_block
    assert "/feedback" not in shell_block


def test_offline_page_is_honest_and_shows_no_cached_trading_data() -> None:
    source = (WEB / "offline.html").read_text(encoding="utf-8")
    assert "Dashboard server unreachable" in source
    assert "No cached prices, balances, positions or AI output" in source
    assert 'href="/"' in source
    assert "Quantment" in source
    assert "$" not in source.split("<code>")[0]


def test_dashboard_page_declares_pwa_shell_and_registers_worker() -> None:
    page = render_page({}, refresh_seconds=0)
    assert '<link rel="manifest" href="/manifest.webmanifest">' in page
    assert '<link rel="icon" type="image/png" sizes="192x192" href="/assets/icon-192.png">' in page
    assert '<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">' in page
    assert 'name="theme-color" content="#05070c"' in page
    assert 'name="apple-mobile-web-app-capable" content="yes"' in page
    assert 'id="installPwaBtn"' in page
    assert "beforeinstallprompt" in page
    assert "navigator.serviceWorker.register('/sw.js'" in page
    assert "scope: '/'" in page
    assert 'id="pwaUpdateBanner"' in page
    assert 'id="pwaUpdateBtn"' in page
    assert "SKIP_WAITING" in page


def test_pwa_static_endpoints_and_csp(tmp_path: Path) -> None:
    ledger = tmp_path / "pwa_ledger.sqlite"
    from tests.test_live_dashboard import _populate_ledger

    _populate_ledger(ledger, finished=False, mode="demo_live")
    server = make_dashboard_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/manifest.webmanifest", timeout=5) as response:
            assert response.status == 200
            assert response.headers["Content-Type"].startswith("application/manifest+json")
            assert json.loads(response.read().decode("utf-8"))["name"] == "Quantment Gold Bot"
        with urllib.request.urlopen(base + "/sw.js", timeout=5) as response:
            assert response.status == 200
            assert response.headers["Content-Type"].startswith("text/javascript")
            assert response.headers["Service-Worker-Allowed"] == "/"
            assert "no-store" in response.headers["Cache-Control"]
        for offline_path in ("/offline", "/offline.html"):
            with urllib.request.urlopen(base + offline_path, timeout=5) as response:
                html = response.read().decode("utf-8")
                assert "Dashboard server unreachable" in html
                assert response.headers["Content-Security-Policy"].find("default-src 'none'") == 0
        with urllib.request.urlopen(base + "/favicon.ico", timeout=5) as response:
            assert response.status == 200
            assert response.headers["Content-Type"] == "image/png"
            assert response.read()[:8] == b"\x89PNG\r\n\x1a\n"
        with urllib.request.urlopen(base + "/assets/icon-192.png", timeout=5) as response:
            assert response.headers["Content-Type"] == "image/png"
            assert response.read()[:8] == b"\x89PNG\r\n\x1a\n"
            assert "max-age=86400" in response.headers["Cache-Control"]
        with urllib.request.urlopen(base + "/", timeout=5) as response:
            page = response.read().decode("utf-8")
            csp = response.headers["Content-Security-Policy"]
            assert "manifest-src 'self'" in csp
            assert "worker-src 'self'" in csp
            assert "script-src 'self' 'unsafe-inline'" in csp
            assert "base-uri 'none'" in csp
            assert '<link rel="manifest" href="/manifest.webmanifest">' in page
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(base + "/assets/not-an-asset.js", timeout=5)
        assert excinfo.value.code == 404
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(base + "/assets/../sw.js", timeout=5)
        assert excinfo.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
