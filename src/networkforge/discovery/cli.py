"""! @brief Network discovery console interface."""

import argparse
import asyncio
import json
from importlib import import_module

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
    server = commands.add_parser("serve", help="Launch the optional NetworkForge Explorer")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8080)
    server.add_argument("--open-browser", action="store_true")
    server.add_argument(
        "--remote", action="store_true", help="Require TLS and NETWORKFORGE_PASSWORD"
    )
    server.add_argument("--cert")
    server.add_argument("--key")
    server.add_argument(
        "--allow-subnet", action="append", default=[], help="Approve one private on-link CIDR"
    )
    server.add_argument("--max-addresses", type=int, default=256)
    server.add_argument("--workers", type=int, default=2, help="Concurrent background jobs")
    server.add_argument("--capacity", type=int, default=16)
    server.add_argument("--retention", type=int, default=900, help="Maximum retention in seconds")
    server.add_argument("--internet", help="Fixed external IPv4 echo target")
    server.add_argument("--hostname", default="example.com", help="Fixed DNS check name")
    args = parser.parse_args()
    result: object
    try:
        if args.command == "serve":
            try:
                return int(import_module("networkforge.explorer.launcher").serve(args))
            except ImportError as exc:
                raise ValueError(
                    "Install Explorer with python -m pip install 'libNetworkForge[web]'"
                ) from exc
            except OSError as exc:
                raise ValueError("Check bind address and TLS configuration.") from exc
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
