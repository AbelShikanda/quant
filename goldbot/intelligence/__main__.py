"""CLI entry: python -m goldbot.intelligence {worker,serve}."""

from __future__ import annotations

import argparse
import threading

from .server import DEFAULT_PORT, make_server
from .service import run_worker


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m goldbot.intelligence")
    sub = parser.add_subparsers(dest="command", required=True)

    worker = sub.add_parser("worker", help="heartbeat + one assessment per fresh snapshot bar")
    worker.add_argument("--snapshot-store", default=None)
    worker.add_argument("--store", default=None)
    worker.add_argument("--runtime-dir", default=None)
    worker.add_argument("--interval-seconds", type=float, default=15.0)
    worker.add_argument("--max-iterations", type=int, default=0)

    serve = sub.add_parser("serve", help="serve read-only intelligence endpoints on loopback")
    serve.add_argument("--store", default=None)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--with-worker", action="store_true", help="also run the worker loop")
    serve.add_argument("--snapshot-store", default=None)
    serve.add_argument("--runtime-dir", default=None)
    serve.add_argument("--interval-seconds", type=float, default=15.0)

    args = parser.parse_args(argv)
    if args.command == "worker":
        return run_worker(
            snapshot_store=args.snapshot_store,
            intelligence_store=args.store,
            runtime_dir=args.runtime_dir,
            interval_seconds=args.interval_seconds,
            max_iterations=args.max_iterations,
        )
    server = make_server(store_path=args.store, host=args.host, port=args.port)
    if args.with_worker:
        thread = threading.Thread(
            target=run_worker,
            kwargs={
                "snapshot_store": args.snapshot_store,
                "intelligence_store": args.store,
                "runtime_dir": args.runtime_dir,
                "interval_seconds": args.interval_seconds,
            },
            daemon=True,
        )
        thread.start()
    print(f"[intelligence] read-only service on http://{args.host}:{args.port}/ (advisory only)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
