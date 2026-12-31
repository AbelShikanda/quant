"""CLI entry: python -m goldbot.prediction {generate,score,worker,calibration}."""

from __future__ import annotations

import argparse
import json

from ..snapshot import read_latest_snapshot
from .service import (
    calibration_api_payload,
    generate_predictions,
    run_worker,
    score_predictions,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m goldbot.prediction")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="generate predictions from the latest feature snapshot")
    gen.add_argument("--snapshot-store", default=None)
    gen.add_argument("--store", default=None)

    score = sub.add_parser("score", help="resolve expired predictions against realized bars")
    score.add_argument("--store", default=None)
    score.add_argument("--ledger", default=None)

    worker = sub.add_parser("worker", help="continuous prediction worker with health heartbeat")
    worker.add_argument("--snapshot-store", default=None)
    worker.add_argument("--store", default=None)
    worker.add_argument("--ledger", default=None)
    worker.add_argument("--runtime-dir", default=None)
    worker.add_argument("--interval-seconds", type=float, default=15.0)
    worker.add_argument("--max-iterations", type=int, default=0)

    calib = sub.add_parser("calibration", help="print calibration report")
    calib.add_argument("--store", default=None)

    args = parser.parse_args(argv)
    if args.command == "generate":
        payload = read_latest_snapshot(args.snapshot_store)
        result = generate_predictions(payload, store_path=args.store)
        print(json.dumps(result, indent=2, sort_keys=True, default=str))
        return 0 if result.get("status") == "ok" else 1
    if args.command == "score":
        from .service import default_price_lookup

        result = score_predictions(
            args.store,
            price_lookup=default_price_lookup(args.ledger) if args.ledger else None,
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.command == "calibration":
        print(json.dumps(calibration_api_payload(args.store), indent=2, sort_keys=True))
        return 0
    return run_worker(
        snapshot_store=args.snapshot_store,
        prediction_store=args.store,
        ledger_path=args.ledger,
        runtime_dir=args.runtime_dir,
        interval_seconds=args.interval_seconds,
        max_iterations=args.max_iterations,
    )


if __name__ == "__main__":
    raise SystemExit(main())
