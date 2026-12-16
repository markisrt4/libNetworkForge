"""! @brief Optional single-process HTTPS or loopback server."""

import argparse
import os
import re
import sys
import webbrowser
from importlib import import_module
from ipaddress import IPv4Address
from pathlib import Path
from threading import Timer

from .security import Policy


def serve(args: argparse.Namespace) -> int:
    """! @brief Validate trusted launch configuration before opening sockets.

    @param args Parsed serve command options.
    @return Exit status.
    """
    if not IPv4Address(args.host).is_loopback and not args.remote:
        raise ValueError("Non-loopback binding requires --remote, TLS and a password.")
    if bool(args.cert) != bool(args.key) or any(
        p and not Path(p).is_file() for p in (args.cert, args.key)
    ):
        raise ValueError("Supply both readable --cert and --key files.")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", args.hostname):
        raise ValueError("Invalid DNS check hostname.")
    policy = Policy(
        host=args.host,
        port=args.port,
        password=os.getenv("NETWORKFORGE_PASSWORD"),
        tls=bool(args.cert),
        allowed=tuple(args.allow_subnet),
        workers=args.workers,
        capacity=args.capacity,
        retention=args.retention,
        max_addresses=args.max_addresses,
        internet=args.internet,
        hostname=args.hostname,
    )
    uvicorn = import_module("uvicorn")
    app = import_module("networkforge.explorer.api").create_app(policy)
    print(
        f"NetworkForge Explorer • {policy.origin} • {len(policy.allowed)} approved networks",
        file=sys.stderr,
    )
    if args.open_browser:
        browser = Timer(1, webbrowser.open, args=(policy.origin,))
        browser.daemon = True
        browser.start()
    uvicorn.run(
        app,
        host=policy.host,
        port=policy.port,
        ssl_certfile=args.cert,
        ssl_keyfile=args.key,
        proxy_headers=False,
        access_log=False,
        server_header=False,
        ws="none",
        limit_concurrency=32,
        timeout_keep_alive=5,
    )
    return 0
