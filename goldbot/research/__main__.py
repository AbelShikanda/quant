"""CLI entry: python -m goldbot.research {run,list,show,worker}."""

from __future__ import annotations

import argparse
import json

from .engine import ANALYSES, run_analysis, run_worker
from .store import ensure_store, list_runs, run_api_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m goldbot.research")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run (or reuse) a deterministic point-in-time analysis")
    run.add_argument("--analysis", required=True, choices=ANALYSES)
    run.add_argument("--params-json", default="{}")
    run.add_argument("--as-of", default=None)
    run.add_argument("--store", default=None)
    run.add_argument("--snapshot-store", default=None)
    run.add_argument("--prediction-store", default=None)

    listing = sub.add_parser("list", help="list stored research runs")
    listing.add_argument("--store", default=None)
    listing.add_argument("--limit", type=int, default=20)
    listing.add_argument("--analysis", default=None)

    show = sub.add_parser("show", help="show one stored research run")
    show.add_argument("--run-id", required=True)
    show.add_argument("--store", default=None)

    worker = sub.add_parser("worker", help="heartbeat + periodic point-in-time analysis")
    worker.add_argument("--analysis", default="feature_summary", choices=ANALYSES)
    worker.add_argument("--store", default=None)
    worker.add_argument("--snapshot-store", default=None)
    worker.add_argument("--prediction-store", default=None)
    worker.add_argument("--runtime-dir", default=None)
    worker.add_argument("--interval-seconds", type=float, default=60.0)
    worker.add_argument("--max-iterations", type=int, default=0)

    init = sub.add_parser("init", help="initialise the research store")
    init.add_argument("--store", default=None)

    args = parser.parse_args(argv)
    if args.command == "run":
        params = json.loads(args.params_json)
        result = run_analysis(
            args.analysis,
            params=params,
            as_of=args.as_of,
            snapshot_store=args.snapshot_store,
            prediction_store=args.prediction_store,
            store_path=args.store,
        )
        print(json.dumps(result, indent=2, sort_keys=True, default=str))
        return 0 if result.get("status") in {"ok", "INSUFFICIENT_DATA", "UNAVAILABLE"} else 1
    if args.command == "init":
        print(json.dumps({"status": "ok", "store": str(ensure_store(args.store))}, sort_keys=True))
        return 0
    if args.command == "list":
        print(json.dumps(list_runs(args.store, limit=args.limit, analysis=args.analysis), indent=2, sort_keys=True, default=str))
        return 0
    if args.command == "show":
        print(json.dumps(run_api_payload(args.run_id, args.store), indent=2, sort_keys=True, default=str))
        return 0
    return run_worker(
        analysis=args.analysis,
        snapshot_store=args.snapshot_store,
        prediction_store=args.prediction_store,
        research_store=args.store,
        runtime_dir=args.runtime_dir,
        interval_seconds=args.interval_seconds,
        max_iterations=args.max_iterations,
    )


if __name__ == "__main__":
    raise SystemExit(main())
