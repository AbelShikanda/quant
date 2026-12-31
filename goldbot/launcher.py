"""Silent one-click launcher for the local Quantment dashboard.

Intended to be started from a Windows shortcut that targets ``pythonw.exe`` so
no console window is ever created:

1. If the read-only dashboard server is not already healthy on loopback,
   start ``goldbot.cli dashboard-live`` detached with no console window.
2. Wait until ``/health`` answers.
3. Start the installed Quantment Chrome PWA (the front-facing app), falling
   back to the default browser at ``http://127.0.0.1:<port>/`` if the PWA is
   not installed.

The launcher is only a convenience wrapper around the existing CLI. It does
not connect to MT5 and does not change trading or scope behaviour.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import socket
import subprocess
import sys
import time
import traceback
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8010
DEFAULT_LEDGER = "reports/demo.execution.ledger.sqlite"
DEFAULT_PROFILE = "config/profiles/micro_50.yaml"
DEFAULT_PWA_APP_ID = "naojmbihmjinodaghnochmkmibondaeh"
DEFAULT_PWA_PROFILE = "Profile 7"
DEFAULT_TIMEOUT_SECONDS = 30.0


class LauncherError(RuntimeError):
    """Raised when the dashboard server or front-end cannot be started."""


def _log_path(root: Path) -> Path:
    return Path(root) / "reports" / "dashboard-launcher.log"


def _write_log(root: Path, message: str) -> None:
    try:
        path = _log_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {message}\n")
    except OSError:
        # Logging must never prevent the launcher from starting the server.
        pass


def _health_ok(host: str, port: int, timeout: float = 1.0) -> bool:
    connection = None
    try:
        connection = http.client.HTTPConnection(host, int(port), timeout=timeout)
        connection.request("GET", "/health")
        response = connection.getresponse()
        body = response.read(4096)
        if response.status != 200:
            return False
        payload = json.loads(body.decode("utf-8", errors="replace"))
        return bool(payload.get("ok"))
    except Exception:  # noqa: BLE001 - any connection/parse failure means "not ready"
        return False
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass


def _port_in_use(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _start_dashboard_server(
    *,
    root: Path,
    host: str,
    port: int,
    ledger: str,
    profile: str,
    python_exe: str | None = None,
) -> tuple[subprocess.Popen, Path, Path]:
    root = Path(root)
    logs_dir = root / "reports"
    logs_dir.mkdir(parents=True, exist_ok=True)
    out_path = logs_dir / f"dashboard-launch-{int(port)}.out.log"
    err_path = logs_dir / f"dashboard-launch-{int(port)}.err.log"
    executable = str(python_exe or sys.executable)
    cmd = [
        executable,
        "-m",
        "goldbot.cli",
        "dashboard-live",
        "--ledger",
        str(ledger),
        "--profile",
        str(profile),
        "--host",
        str(host),
        "--port",
        str(int(port)),
    ]
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    creationflags = 0
    if sys.platform == "win32":
        # CREATE_NO_WINDOW hides any console; CREATE_NEW_PROCESS_GROUP keeps the
        # detached server independent of the short-lived launcher process.
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    with out_path.open("ab") as out_handle, err_path.open("ab") as err_handle:
        process = subprocess.Popen(
            cmd,
            cwd=str(root),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out_handle,
            stderr=err_handle,
            creationflags=creationflags,
            close_fds=True,
        )
    return process, out_path, err_path


def _wait_until_healthy(
    process: subprocess.Popen | None,
    host: str,
    port: int,
    timeout: float,
) -> None:
    deadline = time.monotonic() + max(0.1, float(timeout))
    while time.monotonic() < deadline:
        if _health_ok(host, port, timeout=0.75):
            return
        if process is not None and process.poll() is not None:
            raise LauncherError(
                f"dashboard server exited with code {process.returncode} before becoming healthy"
            )
        time.sleep(0.15)
    raise LauncherError(
        f"dashboard server did not become healthy on {host}:{port} within {timeout:.0f}s"
    )


def _find_chrome_proxy() -> Path | None:
    candidates: list[Path] = []
    for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env_name)
        if base:
            candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome_proxy.exe")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(
            Path(local) / "Google" / "Chrome" / "Application" / "chrome_proxy.exe"
        )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _pwa_command(app_id: str, profile: str) -> list[str] | None:
    if not app_id:
        return None
    proxy = _find_chrome_proxy()
    if proxy is None:
        return None
    local = os.environ.get("LOCALAPPDATA")
    if local and profile:
        profile_dir = Path(local) / "Google" / "Chrome" / "User Data" / profile
        if not profile_dir.exists():
            return None
    return [
        str(proxy),
        f"--profile-directory={profile}",
        f"--app-id={app_id}",
    ]


def _open_frontend(
    *,
    host: str,
    port: int,
    app_id: str,
    profile: str,
) -> str:
    url = f"http://{host}:{int(port)}/"
    command = _pwa_command(app_id, profile)
    if command is not None:
        creationflags = 0
        if sys.platform == "win32":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            command,
            cwd=str(Path(command[0]).parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            close_fds=True,
        )
        return "pwa"
    try:
        webbrowser.open(url, new=2)
    except Exception as exc:  # noqa: BLE001
        raise LauncherError(f"failed to open front-end URL {url}: {exc}") from exc
    return "browser"


def launch_dashboard(
    *,
    root: Path | str = ROOT,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    ledger: str = DEFAULT_LEDGER,
    profile: str = DEFAULT_PROFILE,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    app_id: str = DEFAULT_PWA_APP_ID,
    pwa_profile: str = DEFAULT_PWA_PROFILE,
    no_browser: bool = False,
) -> dict[str, object]:
    root_path = Path(root)
    started = False
    process: subprocess.Popen | None = None
    out_path: Path | None = None
    err_path: Path | None = None

    if _health_ok(host, port):
        _write_log(root_path, f"server already healthy on {host}:{port}")
    else:
        if _port_in_use(host, port):
            raise LauncherError(
                f"port {port} is held by a process that is not the Gold Bot dashboard"
            )
        _write_log(root_path, f"starting dashboard server on {host}:{port}")
        process, out_path, err_path = _start_dashboard_server(
            root=root_path,
            host=host,
            port=port,
            ledger=ledger,
            profile=profile,
        )
        started = True
        try:
            _wait_until_healthy(process, host, port, timeout)
        except Exception as exc:
            _write_log(
                root_path,
                f"server failed to become healthy: {type(exc).__name__}: {exc} "
                f"(stderr log: {err_path})",
            )
            if process.poll() is None:
                try:
                    process.terminate()
                except Exception:  # noqa: BLE001
                    pass
            raise
        _write_log(root_path, f"dashboard server healthy (pid {process.pid})")

    frontend = "none"
    if not no_browser:
        frontend = _open_frontend(host=host, port=port, app_id=app_id, profile=pwa_profile)
        _write_log(root_path, f"front-end launched: {frontend}")

    return {
        "started": started,
        "frontend": frontend,
        "pid": process.pid if process is not None else None,
        "out_log": str(out_path) if out_path is not None else None,
        "err_log": str(err_path) if err_path is not None else None,
    }


def _show_message_box(title: str, text: str) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
    except Exception:  # noqa: BLE001
        pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="goldbot.launcher",
        description="Start the local Gold Bot dashboard server silently and open the PWA",
    )
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--ledger", default=DEFAULT_LEDGER)
    parser.add_argument("--profile", default=DEFAULT_PROFILE)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--pwa-app-id", default=DEFAULT_PWA_APP_ID)
    parser.add_argument("--pwa-profile", default=DEFAULT_PWA_PROFILE)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--message-box-on-error",
        action="store_true",
        help="show a Windows dialog if startup fails (useful for hidden shortcuts)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        launch_dashboard(
            root=ROOT,
            host=args.host,
            port=args.port,
            ledger=args.ledger,
            profile=args.profile,
            timeout=args.timeout,
            app_id=args.pwa_app_id,
            pwa_profile=args.pwa_profile,
            no_browser=args.no_browser,
        )
    except Exception as exc:  # noqa: BLE001 - hidden launcher must record failures
        _write_log(ROOT, f"launch failed: {type(exc).__name__}: {exc}\n{traceback.format_exc()}")
        if args.message_box_on_error:
            _show_message_box(
                "Gold Bot failed to start",
                f"{type(exc).__name__}: {exc}\n\nSee reports\\dashboard-launcher.log for details.",
            )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
