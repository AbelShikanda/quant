"""Standalone loopback HTTP server for the optional intelligence service (stdlib only)."""

from __future__ import annotations

import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .. import api_v1
from .. import version as _version
from .service import assessments_api_payload, latest_api_payload

LOGGER = logging.getLogger("goldbot.intelligence.server")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8020


class IntelligenceServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler], *, store_path: str | Path | None):
        self.store_path = store_path
        super().__init__(address, handler)


class IntelligenceHandler(BaseHTTPRequestHandler):
    server: IntelligenceServer
    server_version = "QuantmentIntelligence"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        LOGGER.debug("%s - %s", self.address_string(), format % args)

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "v": 1,
                    "ok": True,
                    "service": "intelligence",
                    "advisory_only": True,
                    "application": _version.application_version(),
                },
            )
            return
        if path == "/api/v1/intelligence/latest":
            self._send_json(
                HTTPStatus.OK,
                api_v1.envelope(latest_api_payload(self.server.store_path)),
            )
            return
        if path == "/api/v1/intelligence/assessments":
            try:
                limit = int((query.get("limit") or ["20"])[0])
            except ValueError:
                limit = 20
            self._send_json(
                HTTPStatus.OK,
                api_v1.envelope(
                    assessments_api_payload(self.server.store_path, limit=limit)
                ),
            )
            return
        self._send_json(
            HTTPStatus.NOT_FOUND,
            api_v1.error_envelope("not found", code="not_found"),
        )

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._send_json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            api_v1.error_envelope("intelligence service is read-only", code="read_only"),
        )


def make_server(
    *,
    store_path: str | Path | None = None,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> IntelligenceServer:
    if host not in {"127.0.0.1", "localhost"}:
        raise ValueError("intelligence service binds to loopback only")
    if not 0 <= int(port) <= 65535:
        raise ValueError("port must be between 0 and 65535")
    return IntelligenceServer((host, int(port)), IntelligenceHandler, store_path=store_path)
