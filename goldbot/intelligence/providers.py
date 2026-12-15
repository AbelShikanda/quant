"""Provider-specific request helpers (OpenCode Go / Console compatible).

OpenCode Go is NOT plain OpenAI-compatible without client headers. Per the
OpenCode Go documentation/API docs:
- Go models use the base URL ``https://opencode.ai/inference/go`` (append
  ``/openai/v1`` for the OpenAI-compatible Chat Completions API);
- requests must identify a client user agent and send a stable
  ``x-opencode-session`` header per conversation.

These helpers are used by the model gateway and the Settings connection probe.
No execution/trading module imports this module.
"""

from __future__ import annotations

import uuid
from urllib.parse import urlparse

OPENCODE_GO_ROOT = "https://opencode.ai/inference/go"
OPENCODE_GO_BASE_URL = f"{OPENCODE_GO_ROOT}/openai/v1"
USER_AGENT = "Quantment/0.6.0 (+local-advisory-intelligence)"


def new_session_id() -> str:
    return "ses_" + uuid.uuid4().hex


def is_opencode_go(base_url: str | None) -> bool:
    if not base_url:
        return False
    parsed = urlparse(base_url.rstrip("/"))
    host = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/")
    return host == "opencode.ai" and path.startswith("/inference/go")


def is_opencode_host(base_url: str | None) -> bool:
    if not base_url:
        return False
    host = (urlparse(base_url.rstrip("/")).hostname or "").lower()
    return host == "opencode.ai" or host.endswith(".opencode.ai")


def build_headers(
    base_url: str | None,
    api_key: str | None,
    *,
    session_id: str | None = None,
    user_agent: str = USER_AGENT,
) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "User-Agent": user_agent}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if is_opencode_host(base_url):
        headers["x-opencode-session"] = session_id or new_session_id()
    return headers
