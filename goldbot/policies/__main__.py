"""CLI entry: python -m goldbot.policies {init,list,register,shadow,promote,events}."""

from __future__ import annotations

import argparse
import json

from .registry import (
    PromotionError,
    PolicyError,
    ensure_registry,
    latest_shadow_evaluation,
    list_events,
    list_policies,
    policies_api_payload,
    promote_policy,
    register_policy,
    run_shadow_evaluation,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m goldbot.policies")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="initialise the registry and seed baseline-1")
    init.add_argument("--store", default=None)

    listing = sub.add_parser("list", help="list policies and events")
    listing.add_argument("--store", default=None)

    register = sub.add_parser("register", help="register a new SHADOW policy")
    register.add_argument("--id", required=True, dest="policy_id")
    register.add_argument("--description", default="")
    register.add_argument("--params-json", required=True, help="JSON string of advisory parameters")
    register.add_argument("--created-by", default="human-operator")
    register.add_argument("--store", default=None)

    shadow = sub.add_parser("shadow", help="shadow-evaluate a SHADOW policy against resolved predictions")
    shadow.add_argument("--id", required=True, dest="policy_id")
    shadow.add_argument("--store", default=None)
    shadow.add_argument("--prediction-store", default=None)

    promote = sub.add_parser("promote", help="human-gated promotion of a shadow-evaluated policy")
    promote.add_argument("--id", required=True, dest="policy_id")
    promote.add_argument("--actor", required=True, help="explicit human approver identity")
    promote.add_argument("--note", default="")
    promote.add_argument("--store", default=None)

    events = sub.add_parser("events", help="list audit events")
    events.add_argument("--store", default=None)
    events.add_argument("--limit", type=int, default=50)

    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            store = ensure_registry(args.store)
            print(json.dumps({"status": "ok", "store": str(store)}, sort_keys=True))
            return 0
        if args.command == "list":
            print(json.dumps(policies_api_payload(args.store), indent=2, sort_keys=True, default=str))
            return 0
        if args.command == "register":
            params = json.loads(args.params_json)
            policy = register_policy(
                args.policy_id,
                params,
                description=args.description,
                created_by=args.created_by,
                store_path=args.store,
            )
            print(json.dumps(policy, indent=2, sort_keys=True))
            return 0
        if args.command == "shadow":
            result = run_shadow_evaluation(
                args.policy_id,
                store_path=args.store,
                prediction_store=args.prediction_store,
            )
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0
        if args.command == "promote":
            policy = promote_policy(
                args.policy_id,
                actor=args.actor,
                note=args.note,
                store_path=args.store,
            )
            print(json.dumps(policy, indent=2, sort_keys=True))
            return 0
        if args.command == "events":
            print(json.dumps(list_events(args.store, limit=args.limit), indent=2, sort_keys=True))
            return 0
    except (PolicyError, PromotionError, ValueError) as exc:
        print(json.dumps({"status": "refused", "reason": str(exc)}, sort_keys=True))
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
