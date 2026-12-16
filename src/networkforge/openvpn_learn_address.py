"""! @brief Authorize OpenVPN learned routes against assigned certificate addresses."""

import json
import sys
from ipaddress import ip_network
from pathlib import Path


def main(argv: list[str]) -> int:
    """! @brief Fail closed for every learned route outside the peer's allocation.

    @param argv Command-line arguments excluding the program name.
    @return Process exit status.
    """
    if len(argv) == 2 and argv[0] == "delete":
        return 0
    if len(argv) != 3 or argv[0] not in {"add", "update"}:
        return 1
    try:
        allocation = json.loads(Path("peer-addresses.json").read_text(encoding="ascii"))
        network = ip_network(argv[1], strict=True)
        if network.prefixlen == network.max_prefixlen:
            return 0 if str(network.network_address) in allocation.get(argv[2], ()) else 1
    except (OSError, TypeError, ValueError):
        pass
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
