from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from goldbot import launcher


class _FakeProcess:
    def __init__(self, pid: int = 4242, returncode: int | None = None) -> None:
        self.pid = pid
        self.returncode = returncode
        self.terminated = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True


def test_launch_starts_server_then_frontend(monkeypatch, tmp_path: Path) -> None:
    events: list[str] = []
    health = iter([False, True])

    monkeypatch.setattr(launcher, "_health_ok", lambda *a, **k: next(health))
    monkeypatch.setattr(launcher, "_port_in_use", lambda *a, **k: False)

    def fake_start(**kwargs):
        events.append("start_server")
        return _FakeProcess(), tmp_path / "out.log", tmp_path / "err.log"

    def fake_frontend(**kwargs):
        events.append("frontend")
        return "pwa"

    monkeypatch.setattr(launcher, "_start_dashboard_server", fake_start)
    monkeypatch.setattr(launcher, "_open_frontend", fake_frontend)

    result = launcher.launch_dashboard(root=tmp_path)

    assert events == ["start_server", "frontend"]
    assert result["started"] is True
    assert result["frontend"] == "pwa"
    assert result["pid"] == 4242


def test_launch_reuses_healthy_server(monkeypatch, tmp_path: Path) -> None:
    events: list[str] = []
    monkeypatch.setattr(launcher, "_health_ok", lambda *a, **k: True)

    def fail_start(**kwargs):
        raise AssertionError("server must not be started when already healthy")

    def fake_frontend(**kwargs):
        events.append("frontend")
        return "pwa"

    monkeypatch.setattr(launcher, "_start_dashboard_server", fail_start)
    monkeypatch.setattr(launcher, "_open_frontend", fake_frontend)

    result = launcher.launch_dashboard(root=tmp_path)

    assert events == ["frontend"]
    assert result["started"] is False
    assert result["pid"] is None


def test_launch_refuses_foreign_port_owner(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(launcher, "_health_ok", lambda *a, **k: False)
    monkeypatch.setattr(launcher, "_port_in_use", lambda *a, **k: True)

    with pytest.raises(launcher.LauncherError, match="not the Gold Bot dashboard"):
        launcher.launch_dashboard(root=tmp_path)


def test_launch_no_browser_starts_only_server(monkeypatch, tmp_path: Path) -> None:
    health = iter([False, True])
    monkeypatch.setattr(launcher, "_health_ok", lambda *a, **k: next(health))
    monkeypatch.setattr(launcher, "_port_in_use", lambda *a, **k: False)
    monkeypatch.setattr(
        launcher,
        "_start_dashboard_server",
        lambda **kwargs: (_FakeProcess(), tmp_path / "out.log", tmp_path / "err.log"),
    )

    def fail_frontend(**kwargs):
        raise AssertionError("frontend must not be opened with no_browser")

    monkeypatch.setattr(launcher, "_open_frontend", fail_frontend)

    result = launcher.launch_dashboard(root=tmp_path, no_browser=True)

    assert result["started"] is True
    assert result["frontend"] == "none"


def test_start_server_uses_hidden_console_and_logs(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured.update(kwargs)
        return _FakeProcess(pid=99)

    monkeypatch.setattr(launcher.subprocess, "Popen", fake_popen)

    process, out_path, err_path = launcher._start_dashboard_server(
        root=tmp_path,
        host="127.0.0.1",
        port=8010,
        ledger="reports/demo.execution.ledger.sqlite",
        profile="config/profiles/micro_50.yaml",
        python_exe="pythonw.exe",
    )

    assert process.pid == 99
    assert out_path == tmp_path / "reports" / "dashboard-launch-8010.out.log"
    assert err_path == tmp_path / "reports" / "dashboard-launch-8010.err.log"
    assert out_path.parent.exists()
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    assert cmd[:5] == [
        "pythonw.exe",
        "-m",
        "goldbot.cli",
        "dashboard-live",
        "--ledger",
    ]
    assert captured["cwd"] == str(tmp_path)
    assert captured["stdin"] is subprocess.DEVNULL
    if launcher.sys.platform == "win32":
        assert captured["creationflags"] & subprocess.CREATE_NO_WINDOW


def test_wait_reports_early_server_exit(monkeypatch) -> None:
    monkeypatch.setattr(launcher, "_health_ok", lambda *a, **k: False)
    process = _FakeProcess(pid=7, returncode=2)

    with pytest.raises(launcher.LauncherError, match="exited with code 2"):
        launcher._wait_until_healthy(process, "127.0.0.1", 8010, timeout=1.0)


def test_pwa_command_resolves_chrome_proxy(monkeypatch, tmp_path: Path) -> None:
    program_files = tmp_path / "Program Files"
    proxy = program_files / "Google" / "Chrome" / "Application" / "chrome_proxy.exe"
    proxy.parent.mkdir(parents=True)
    proxy.write_text("proxy", encoding="utf-8")
    local = tmp_path / "local"
    (local / "Google" / "Chrome" / "User Data" / "Profile 7").mkdir(parents=True)

    monkeypatch.setenv("ProgramFiles", str(program_files))
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local))

    command = launcher._pwa_command("app-id-123", "Profile 7")
    assert command == [
        str(proxy),
        "--profile-directory=Profile 7",
        "--app-id=app-id-123",
    ]


def test_open_frontend_falls_back_to_browser(monkeypatch) -> None:
    monkeypatch.setattr(launcher, "_pwa_command", lambda app_id, profile: None)
    opened: list[tuple[str, int]] = []
    monkeypatch.setattr(
        launcher.webbrowser, "open", lambda url, new=0: opened.append((url, new)) or True
    )

    assert (
        launcher._open_frontend(
            host="127.0.0.1", port=8010, app_id="x", profile="Profile 7"
        )
        == "browser"
    )
    assert opened == [("http://127.0.0.1:8010/", 2)]


def test_health_ok_parses_ok(monkeypatch) -> None:
    class _Response:
        status = 200

        def read(self, _size: int) -> bytes:
            return json.dumps({"ok": True}).encode("utf-8")

    class _Connection:
        def __init__(self, host, port, timeout=None):
            self.host = host
            self.port = port

        def request(self, method, path):
            assert method == "GET"
            assert path == "/health"

        def getresponse(self):
            return _Response()

        def close(self):
            pass

    monkeypatch.setattr(launcher.http.client, "HTTPConnection", _Connection)
    assert launcher._health_ok("127.0.0.1", 8010) is True
