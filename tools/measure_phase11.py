"""Local performance measurements for the Phase 11 evidence pack.

Uses a synthetic ledger and temporary stores, so no real account data is read.
Stdlib only; intended for the owner's machine. Results are current-environment
numbers, not a Phase 0 comparison (no prior baseline was recorded).

    python tools/measure_phase11.py
"""

from __future__ import annotations

import http.client
import json
import os
import statistics
import sys
import tempfile
import threading
import time
import tracemalloc
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        os.environ["QUANTMENT_INTELLIGENCE_STORE"] = str(tmp_path / "intelligence.sqlite")
        os.environ["QUANTMENT_PREDICTION_STORE"] = str(tmp_path / "predictions.sqlite")
        os.environ["QUANTMENT_POLICY_STORE"] = str(tmp_path / "policies.sqlite")
        os.environ["QUANTMENT_RESEARCH_STORE"] = str(tmp_path / "research.sqlite")
        os.environ["QUANTMENT_SNAPSHOT_STORE"] = str(tmp_path / "snapshots.sqlite")
        from goldbot import live_dashboard, snapshot
        from goldbot.live_dashboard_ui import render_page
        from tests.test_live_dashboard import _populate_ledger

        ledger = tmp_path / "synthetic.sqlite"
        _populate_ledger(ledger, finished=False, mode="demo_live")

        # Warm caches once.
        state = live_dashboard.load_state(ledger, max_rows=5)
        render_page(state, refresh_seconds=2.0)

        state_times = []
        for _ in range(15):
            start = time.perf_counter()
            state = live_dashboard.load_state(ledger, max_rows=5)
            state_times.append((time.perf_counter() - start) * 1000)
        state_json = json.dumps({"v": 1, "ok": True, "state": state}, default=str).encode("utf-8")

        render_times = []
        for _ in range(15):
            start = time.perf_counter()
            page_html = render_page(state, refresh_seconds=2.0)
            render_times.append((time.perf_counter() - start) * 1000)

        tracemalloc.start()
        live_dashboard.load_state(ledger, max_rows=5)
        _, state_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        tracemalloc.start()
        html_ev = render_page(state, refresh_seconds=2.0)
        _, html_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        snapshot_times = []
        for _ in range(10):
            start = time.perf_counter()
            snapshot.capture_snapshot(ledger, tmp_path / "snapshots.sqlite")
            snapshot_times.append((time.perf_counter() - start) * 1000)

        server = live_dashboard.make_server(
            ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5, refresh_seconds=2.0
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        endpoints = [
            "/api/state",
            "/api/v1/system/versions",
            "/api/v1/system/services",
            "/api/v1/deployment",
            "/api/v1/market/snapshot",
            "/api/v1/intelligence/latest",
            "/api/v1/intelligence/assessments",
            "/api/v1/predictions/latest",
            "/api/v1/predictions/calibration",
            "/api/v1/policies",
            "/api/v1/policies/active",
            "/api/v1/research/runs?limit=3",
            "/api/v1/governance",
        ]
        port = server.server_address[1]
        results: dict[str, object] = {}
        try:
            endpoint_results = {}
            for endpoint in endpoints:
                url = f"http://127.0.0.1:{port}{endpoint}"
                with urllib.request.urlopen(url, timeout=10) as response:
                    body = response.read()
                timings = []
                for _ in range(15):
                    start = time.perf_counter()
                    with urllib.request.urlopen(url, timeout=10) as response:
                        response.read()
                    timings.append((time.perf_counter() - start) * 1000)
                endpoint_results[endpoint] = {
                    "bytes": len(body),
                    "median_ms": round(statistics.median(timings), 3),
                    "p95_ms": round(sorted(timings)[int(0.95 * (len(timings) - 1))], 3),
                }
            results["endpoints"] = endpoint_results

            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            connection.request("GET", "/api/stream")
            response = connection.getresponse()
            buffer = b""
            while b"\n\n" not in buffer:
                chunk = response.read(1024)
                if not chunk:
                    break
                buffer += chunk
            event = buffer.split(b"\n\n", 1)[0]
            connection.close()
            results["sse"] = {
                "first_event_bytes": len(event),
                "refresh_seconds": 2.0,
                "estimated_bytes_per_minute": round(len(event) * (60.0 / 2.0), 1),
            }
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        results["state"] = {
            "payload_bytes": len(state_json),
            "load_state_median_ms": round(statistics.median(state_times), 3),
            "load_state_p95_ms": round(sorted(state_times)[int(0.95 * (len(state_times) - 1))], 3),
            "tracemalloc_peak_kib": round(state_peak / 1024, 1),
        }
        results["ui"] = {
            "html_bytes": len(page_html.encode("utf-8")),
            "render_page_median_ms": round(statistics.median(render_times), 3),
            "tracemalloc_peak_kib": round(html_peak / 1024, 1),
        }
        results["snapshot"] = {
            "capture_median_ms": round(statistics.median(snapshot_times), 3),
            "captures": len(snapshot_times),
        }
        results["environment"] = {
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "note": "Synthetic ledger; optional services empty/unconfigured; values are current-environment only.",
        }
        print(json.dumps(results, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
