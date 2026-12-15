"""Read-only GitHub Pages deployment status (no trading authority).

Three honest states are exposed:

* ``NOT_CONFIGURED`` - no repository configured in the environment;
* ``CONFIGURED_UNVERIFIED`` - a repository is set but no successful GitHub API
  read has confirmed a Pages URL;
* ``VERIFIED`` - a real GitHub API response returned an HTTPS Pages URL.

The token is read from ``QUANTMENT_GITHUB_TOKEN`` on the server only and is
never returned in the payload. This module does not import MT5, the ledger,
the agent or any execution module.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Callable

SCHEMA_VERSION = 1
REPO_ENV = "QUANTMENT_GITHUB_REPO"
TOKEN_ENV = "QUANTMENT_GITHUB_TOKEN"
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _base_payload(
    *, repo: str | None, token: str | None, status: str, reason: str
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "configured": bool(repo),
        "verified": status == "VERIFIED",
        "checked_remotely": False,
        "repo": repo,
        "url": None,
        "token_configured": bool(token),
        "reason": reason,
    }


def deployment_status(
    *,
    repo: str | None = None,
    token: str | None = None,
    verify: bool = False,
    opener: Callable[..., Any] | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Return the deployment state; never includes the token."""
    repo_value = (repo if repo is not None else os.environ.get(REPO_ENV, "")).strip()
    token_value = (token if token is not None else os.environ.get(TOKEN_ENV, "")).strip() or None
    if not repo_value:
        return _base_payload(
            repo=None,
            token=token_value,
            status="NOT_CONFIGURED",
            reason="Set QUANTMENT_GITHUB_REPO (owner/repo) to configure a Pages preview; nothing is assumed.",
        )
    if not _REPO_RE.match(repo_value):
        return _base_payload(
            repo=None,
            token=token_value,
            status="NOT_CONFIGURED",
            reason="QUANTMENT_GITHUB_REPO must look like owner/repo; the configured value was rejected.",
        )
    payload = _base_payload(
        repo=repo_value,
        token=token_value,
        status="CONFIGURED_UNVERIFIED",
        reason="Repository configured; Pages URL is unverified. A URL is reported only after a real GitHub API read.",
    )
    if not verify:
        return payload
    if not token_value:
        payload["reason"] = (
            f"Remote verification needs {TOKEN_ENV} on the server; token not configured."
        )
        return payload
    url = f"https://api.github.com/repos/{repo_value}/pages"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token_value}",
            "User-Agent": "quantment-local-deployment-check",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    fetch = opener or urllib.request.urlopen
    try:
        with fetch(request, timeout=timeout) as response:
            body = response.read(1024 * 256)
        data = json.loads(body.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        payload["checked_remotely"] = True
        payload["reason"] = (
            "GitHub API returned HTTP 404: Pages not enabled or not visible to this token."
            if exc.code == 404
            else f"GitHub API returned HTTP {exc.code}; the URL remains unverified."
        )
        return payload
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        payload["checked_remotely"] = True
        payload["reason"] = (
            f"GitHub API check failed ({type(exc).__name__}); the URL remains unverified."
        )
        return payload
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        payload["checked_remotely"] = True
        payload["reason"] = (
            f"GitHub API response was not valid JSON ({type(exc).__name__}); "
            "the URL remains unverified."
        )
        return payload
    payload["checked_remotely"] = True
    html_url = data.get("html_url") if isinstance(data, dict) else None
    if isinstance(html_url, str) and html_url.startswith("https://"):
        payload["status"] = "VERIFIED"
        payload["verified"] = True
        payload["url"] = html_url
        payload["reason"] = "Verified from a live GitHub API response."
        return payload
    payload["reason"] = (
        "GitHub API responded but did not include an HTTPS Pages URL; the URL remains unverified."
    )
    return payload


def deployment_api_payload(*, verify: bool = False) -> dict[str, Any]:
    payload = deployment_status(verify=verify)
    payload["read_only"] = True
    return payload
