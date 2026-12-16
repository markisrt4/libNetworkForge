"""! @brief Network discovery console interface."""

import argparse
import asyncio
import json

from . import DiscoveryError, diagnose, scan, snapshot


def main() -> int:
    """! @brief Print a requested observation as JSON.

    @return Zero on completion or two on request failure.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="Compact JSON")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in (
        "status",
        "interfaces",
        "addresses",
        "routes",
        "gateways",
        "dns",
        "neighbors",
        "diagnose",
        "scan",
    ):
        sub = commands.add_parser(name)
        sub.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if name == "diagnose":
            sub.add_argument("--retries", type=int, default=0)
            sub.add_argument("--include-upstream", action="store_true")
            sub.add_argument("--hostname", default="example.com")
            sub.add_argument("--internet", help="IPv4 echo target")
            sub.add_argument("--timeout", type=float, default=3)
        if name == "scan":
            sub.add_argument("cidr")
            sub.add_argument("--reverse-dns", action="store_true")
            sub.add_argument("--mdns", action="store_true")
            sub.add_argument("--max-addresses", type=int, default=256)
            sub.add_argument("--lookup-timeout", type=float, default=1)
            sub.add_argument("--authorized", action="store_true")
            sub.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    result: object
    try:
        if args.command == "scan":
            result = asyncio.run(
                scan(
                    args.cidr,
                    authorized=args.authorized,
                    timeout=args.timeout,
                    reverse_dns=args.reverse_dns,
                    mdns=args.mdns,
                    max_addresses=args.max_addresses,
                    lookup_timeout=args.lookup_timeout,
                )
            )
        else:
            state = snapshot()
            if args.command == "diagnose":
                result = diagnose(
                    state,
                    args.hostname,
                    args.internet,
                    args.timeout,
                    retries=args.retries,
                    include_upstream=args.include_upstream,
                )
            elif args.command == "status":
                result = state
            elif args.command == "routes":
                result = {
                    "routes": state["routes"],
                    "rules": state["rules"],
                    "defaults": state["defaults"],
                }
            else:
                result = state.get(args.command)
    except (DiscoveryError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(result, indent=None if args.json else 2))
    return 0
