"""! @brief Shared classic DNS isolation rules and expected nftables inventory."""

from typing import Any

from ..firewall_rules import validate_interface


def _selectors(ingress: str, egress: str) -> tuple[tuple[str, str, str, str], ...]:
    validate_interface(ingress)
    validate_interface(egress)
    if ingress == egress:
        raise ValueError("DNS isolation interfaces must differ")
    return (
        ("input", "iifname", "==", ingress),
        ("output", "oifname", "!=", egress),
    )


def render_dns_guard(ingress: str, egress: str) -> str:
    """! @brief Block local LAN DNS and host DNS outside the permitted egress.

    @param ingress Linux interface name for incoming LAN traffic.
    @param egress Linux interface name for the permitted outbound traffic.
    @return nftables input and output chain definitions for TCP and UDP port 53.
    @exception ValueError If the interface identifiers are invalid or identical.
    """
    lines: list[str] = []
    for hook, key, op, interface in _selectors(ingress, egress):
        lines.extend(
            [
                f"    chain dns_{hook} {{",
                f"        type filter hook {hook} priority -10; policy accept;",
            ]
        )
        selector = f'{key} {"!= " if op == "!=" else ""}"{interface}"'
        for protocol in ("udp", "tcp"):
            lines.append(f"        {selector} {protocol} dport 53 drop")
        lines.append("    }")
    return "\n".join(lines) + "\n"


def dns_guard_inventory(
    ingress: str, egress: str, *, family: str, table: str
) -> list[tuple[str, dict[str, Any]]]:
    """! @brief Describe exact JSON semantics for the DNS isolation chains.

    @param ingress Linux interface name for incoming LAN traffic.
    @param egress Linux interface name for the permitted outbound traffic.
    @param family nftables address family for the expected table.
    @param table nftables table name for the expected chains.
    @return Expected chain and rule entries for the requested table.
    @exception ValueError If the interface identifiers are invalid or identical.
    """
    common = {"family": family, "table": table}
    expected: list[tuple[str, dict[str, Any]]] = []
    for hook, key, op, interface in _selectors(ingress, egress):
        chain = f"dns_{hook}"
        expected.append(
            (
                "chain",
                {
                    **common,
                    "name": chain,
                    "type": "filter",
                    "hook": hook,
                    "prio": -10,
                    "policy": "accept",
                },
            )
        )
        for protocol in ("udp", "tcp"):
            expected.append(
                (
                    "rule",
                    {
                        **common,
                        "chain": chain,
                        "expr": [
                            {
                                "match": {
                                    "left": {"meta": {"key": key}},
                                    "op": op,
                                    "right": interface,
                                }
                            },
                            {
                                "match": {
                                    "left": {"payload": {"protocol": protocol, "field": "dport"}},
                                    "op": "==",
                                    "right": 53,
                                }
                            },
                            {"drop": None},
                        ],
                    },
                )
            )
    return expected
