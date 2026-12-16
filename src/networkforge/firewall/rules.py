"""! @brief Common validated nftables rule rendering primitives."""

import re


def validate_interface(interface: str) -> None:
    """! @brief Reject unsafe Linux interface identifiers.

    @param interface Linux network interface name.
    @exception ValueError If the interface identifier is invalid.
    """
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}", interface):
        raise ValueError("Invalid firewall interface")


def render_ipv4_masquerade(ingress: str, egress: str, *, chain: str) -> str:
    """! @brief Render an IPv4-only postrouting masquerade chain.

    @param ingress Linux interface name for incoming LAN traffic.
    @param egress Linux interface name for the permitted outbound traffic.
    @param chain Name of the nftables masquerade chain.
    @return Ruleset text for the requested IPv4 masquerade chain.
    @exception ValueError If the interface or chain identifiers are invalid.
    """
    validate_interface(ingress)
    validate_interface(egress)
    if ingress == egress:
        raise ValueError("NAT interfaces must differ")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", chain):
        raise ValueError("Invalid NAT chain name")
    return (
        f"    chain {chain} {{\n"
        "        type nat hook postrouting priority 90; policy accept;\n"
        f'        iifname "{ingress}" oifname "{egress}" meta nfproto ipv4 masquerade\n'
        "    }\n"
    )
