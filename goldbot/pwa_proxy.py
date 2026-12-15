"""Optional TLS + token front end for phone access to the local dashboard.

The dashboard itself stays loopback-only and unauthenticated by design. This
process is the only supported way to reach it from another device:

  * TLS is terminated here with a certificate supplied by the owner (for a phone,
    the issuing local CA must be trusted on that phone);
  * a long random bearer token is required (query token, cookie or header);
  * binding to a non-loopback address is refused unless ``--allow-lan`` and a
    token are both supplied explicitly;
  * public tunnels are not supported.

It forwards requests to the loopback dashboard. It is a convenience/security
boundary, not a substitute for a full identity system; use it only on a trusted
local network with devices you control.
"""

from __future__ import annotations

import argparse
import hmac
import http.client
import os
import ssl
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

TOKEN_ENV = "QUANTMENT_PWA_TOKEN"
COOKIE_NAME = "quantment_pwa_token"
MIN_TOKEN_LENGTH = 24
DEFAULT_UPSTREAM = "http://127.0.0.1:8010"
MAX_BODY_BYTES = 8 * 1024 * 1024
_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}


class ProxyConfigError(ValueError):
    """Raised for unsafe proxy configuration."""


def is_loopback(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


def validate_bind(host: str, *, allow_lan: bool, token: str | None) -> None:
    """LAN exposure requires both an explicit flag and a strong token."""
    if is_loopback(host):
        return
    if not allow_lan:
        raise ProxyConfigError(
            "refusing to bind a non-loopback address without --allow-lan; "
            "public exposure/tunnels are not supported"
        )
    if not token or len(token) < MIN_TOKEN_LENGTH:
        raise ProxyConfigError(
            f"refusing LAN binding: set {TOKEN_ENV} to a token of at least {MIN_TOKEN_LENGTH} characters"
        )


def _cookie_token(cookie_header: str | None) -> str | None:
    if not cookie_header:
        return None
    for part in cookie_header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE_NAME:
            return value
    return None


def authorize(
    *,
    token: str | None,
    query: dict[str, list[str]] | None = None,
    headers: Any = None,
) -> tuple[bool, str | None]:
    """Return (allowed, token_from_query). Constant-time comparisons."""
    if not token:
        return True, None  # loopback-only mode without a token configured
    supplied = None
    query_token = None
    if query:
        values = query.get("token") or []
        if values:
            query_token = values[0]
            supplied = query_token
    if supplied is None and headers is not None:
        auth = headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            supplied = auth[7:].strip()
        else:
            supplied = _cookie_token(headers.get("Cookie"))
    if supplied is None:
        return False, None
    return hmac.compare_digest(str(supplied), str(token)), query_token


class _Upstream:
    def __init__(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme != "http" or not parsed.hostname:
            raise ProxyConfigError("upstream must be an http:// loopback URL")
        if not is_loopback(parsed.hostname):
            raise ProxyConfigError("upstream must be loopback (the dashboard binds loopback only)")
        self.host = parsed.hostname
        self.port = parsed.port or 80
        self.prefix = parsed.path.rstrip("/")


class PwaProxyHandler(BaseHTTPRequestHandler):
    server_version = "QuantmentPwaProxy/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    @property
    def _token(self) -> str | None:
        return getattr(self.server, "pwa_token", None)

    def _redirect_with_cookie(self, token: str, location: str) -> None:
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        self.send_header(
            "Set-Cookie",
            f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Strict; Secure",
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _reject(self) -> None:
        body = b"unauthorized: provide the local PWA token"
        self.send_response(HTTPStatus.UNAUTHORIZED)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("WWW-Authenticate", 'Bearer realm="quantment-local"')
        self.end_headers()
        self.wfile.write(body)

    def _authorize_or_fail(self) -> str:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query, keep_blank_values=True)
        allowed, query_token = authorize(token=self._token, query=query, headers=self.headers)
        if not allowed:
            self._reject()
            return ""
        if query_token:
            clean = {key: value for key, value in query.items() if key != "token"}
            location = parsed.path or "/"
            if clean:
                location += "?" + urlencode(clean, doseq=True)
            self._redirect_with_cookie(str(self._token), location)
            return ""
        return parsed.path or "/"

    def _forward(self) -> None:
        path = self._authorize_or_fail()
        if path == "":
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            self._reject()
            return
        body = self.rfile.read(length) if length > 0 else None
        upstream = getattr(self.server, "upstream")
        connection = http.client.HTTPConnection(upstream.host, upstream.port, timeout=30)
        try:
            target = upstream.prefix + path
            query = urlparse(self.path).query
            if query:
                target += "?" + query
            headers = {
                key: value
                for key, value in self.headers.items()
                if key.lower() not in _HOP_BY_HOP
            }
            headers["X-Forwarded-Proto"] = "https"
            connection.request(self.command, target, body=body, headers=headers)
            response = connection.getresponse()
            payload = response.read()
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in _HOP_BY_HOP:
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            self.wfile.flush()
        except OSError:
            body = b"dashboard upstream unreachable"
            self.send_response(HTTPStatus.BAD_GATEWAY)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        finally:
            connection.close()

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        self._forward()

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        self._forward()


class PwaProxyServer(ThreadingHTTPServer):
    daemon_threads = True


def make_proxy_server(
    *,
    host: str,
    port: int,
    cert: str,
    key: str,
    token: str | None,
    upstream_url: str = DEFAULT_UPSTREAM,
    allow_lan: bool = False,
) -> PwaProxyServer:
    validate_bind(host, allow_lan=allow_lan, token=token)
    upstream = _Upstream(upstream_url)
    server = PwaProxyServer((host, port), PwaProxyHandler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=cert, keyfile=key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.pwa_token = token  # type: ignore[attr-defined]
    server.upstream = upstream  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m goldbot.pwa_proxy")
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--listen", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    parser.add_argument("--allow-lan", action="store_true")
    args = parser.parse_args(argv)
    token = os.environ.get(TOKEN_ENV) or None
    try:
        server = make_proxy_server(
            host=args.listen,
            port=args.port,
            cert=args.cert,
            key=args.key,
            token=token,
            upstream_url=args.upstream,
            allow_lan=args.allow_lan,
        )
    except (ProxyConfigError, OSError, ssl.SSLError) as exc:
        print(f"pwa_proxy refused: {exc}", file=sys.stderr)
        return 2
    print(f"pwa_proxy listening on https://{args.listen}:{args.port} -> {args.upstream}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
