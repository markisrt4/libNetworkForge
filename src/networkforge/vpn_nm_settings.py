"""! @brief Inspect loaded NetworkManager settings without requesting secrets."""

from collections.abc import Callable

from .profile_lifecycle import LifecycleError


def verify_loaded_settings(
    runner: Callable[[list[str]], str], identifier: str, interface: str
) -> None:
    """! @brief Reject loaded settings that conflict with managed routing.

    @param runner Callback used to submit nftables commands.
    @param identifier Expected managed connection identifier.
    @param interface Linux network interface name.
    """
    expected = {
        "connection.uuid": identifier,
        "connection.type": "wireguard",
        "connection.interface-name": interface,
        "connection.autoconnect": "no",
        "wireguard.peer-routes": "no",
        "ipv4.never-default": "yes",
        "ipv6.never-default": "yes",
        "ipv4.gateway": "",
        "ipv6.gateway": "",
        "ipv4.routes": "",
        "ipv6.routes": "",
        "ipv4.routing-rules": "",
        "ipv6.routing-rules": "",
    }
    for field, value in expected.items():
        actual = runner(
            ["--escape", "no", "-g", field, "connection", "show", "uuid", identifier]
        ).strip()
        if actual != value:
            raise LifecycleError(f"Unexpected loaded VPN setting: {field}")
