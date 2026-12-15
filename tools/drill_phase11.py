"""Local, synthetic failure-independence drills for the Phase 11 evidence pack.

This does NOT replace live MT5/reconnect/kill-switch drills. It mechanically
demonstrates three local properties using temporary stores only:

1. the dashboard can read a live ledger while an optional intelligence loopback
   service is running, and keeps serving after that service is killed;
2. the deterministic ledger writer can append a new run/decision after the
   dashboard process is stopped (dashboard is not on the bot's write path);
3. optional AI/intelligence endpoints degrade to honest states when the service
   is gone; deterministic state loading still succeeds.

Run: python tools/drill_phase11.py
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        os.environ["QUANTMENT_INTELLIGENCE_STORE"] = str(tmp_path / "intelligence.sqlite")
        os.environ["QUANTMENT_PREDICTION_STORE"] = str(tmp_path / "predictions.sqlite")
        os.environ["QUANTMENT_POLICY_STORE"] = str(tmp_path / "policies.sqlite")
        os.environ["QUANTMENT_RESEARCH_STORE"] = str(tmp_path / "research.sqlite")
        os.environ["QUANTMENT_SNAPSHOT_STORE"] = str(tmp_path / "snapshots.sqlite")
        os.environ["QUANTMENT_LLM_PROVIDER"] = "none"

        from goldbot import live_dashboard
        from goldbot.ledger import Ledger
        from tests.test_live_dashboard import SCHEMA, _decision, _market, _populate_ledger

        ledger = tmp_path / "drill.sqlite"
        _populate_ledger(ledger, finished=False, mode="demo_live")

        intel_port = _free_port()
        intel_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "goldbot.intelligence",
                "serve",
                "--store",
                str(tmp_path / "intelligence.sqlite"),
                "--port",
                str(intel_port),
            ],
            cwd=str(ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        intel_health = False
        deadline = time.time() + 10
        while time.time() < deadline:
            if intel_proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{intel_port}/health", timeout=1) as resp:
                    if resp.status == 200:
                        intel_health = True
                        break
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)

        server = live_dashboard.make_server(
            ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/api/state", timeout=5) as resp:
                state_before = json.loads(resp.read().decode("utf-8"))
                dashboard_before_status = resp.status

            intel_proc.kill()
            intel_proc.wait(timeout=5)
            intel_socket_down = False
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{intel_port}/health", timeout=1)
            except (urllib.error.URLError, OSError):
                intel_socket_down = True

            with urllib.request.urlopen(base + "/api/state", timeout=5) as resp:
                state_after = json.loads(resp.read().decode("utf-8"))
                dashboard_after_status = resp.status
            with urllib.request.urlopen(base + "/api/v1/intelligence/latest", timeout=5) as resp:
                intel_latest = json.loads(resp.read().decode("utf-8"))
            with urllib.request.urlopen(base + "/api/v1/system/services", timeout=5) as resp:
                services = json.loads(resp.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
            if intel_proc.poll() is None:
                intel_proc.kill()
                intel_proc.wait(timeout=5)

        # Dashboard is now stopped; append a deterministic ledger run/decision directly.
        before_state = live_dashboard.load_state(ledger, max_rows=5)
        started2 = datetime(2026, 1, 19, 15, 30, tzinfo=timezone.utc)
        new_decision = _decision(started2)
        with Ledger(ledger, schema_path=SCHEMA) as ledger_writer:
            ledger_writer.start_run(
                run_id="run-live-dashboard",
                scope_id="gold.v1",
                manifest_hash="manifest-abc",
                started_at_utc=datetime(2026, 1, 19, 15, 15, tzinfo=timezone.utc),
                summary={
                    "mode": "demo_live",
                    "account_profile": "standard_1k",
                    "account_profile_description": "standard profile",
                    "high_risk_override": False,
                    "promotion_eligible": True,
                    "initial_equity": 1000.0,
                },
            )
            ledger_writer.record_decision(new_decision, scope_id="gold.v1", market=_market())
        after_state = live_dashboard.load_state(ledger, max_rows=5)

        report = {
            "intelligence_service_started": intel_health,
            "intelligence_killed_and_unreachable": intel_socket_down,
            "dashboard_state_before_status": dashboard_before_status,
            "dashboard_state_after_intel_kill_status": dashboard_after_status,
            "dashboard_state_readable_after_intel_kill": bool(
                dashboard_after_status == 200 and state_after.get("state", {}).get("ledger_exists")
            ),
            "intelligence_latest_envelope": intel_latest,
            "services_envelope_ok_after_intel_kill": bool(services.get("ok")),
            "services_after_intel_kill_data_keys": sorted((services.get("data") or {}).keys()),
            "writer_before_stop_run_id": before_state.get("run_id"),
            "writer_after_dashboard_stop_run_id": after_state.get("run_id"),
            "writer_after_dashboard_stop_decision_count": after_state.get("counts", {}).get("decisions"),
            "note": (
                "Synthetic local drill only. No live MT5 terminal, broker session, real agent process, "
                "real model provider or live network condition was involved."
            ),
        }
        print(json.dumps(report, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
