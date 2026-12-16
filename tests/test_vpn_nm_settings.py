"""Tests for loaded NetworkManager VPN settings."""

import pytest

from networkforge.profile_lifecycle import LifecycleError
from networkforge.vpn_nm_settings import verify_loaded_settings

VALUES = {
    "connection.uuid": "managed",
    "connection.type": "wireguard",
    "connection.interface-name": "wg0",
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


def test_matching_settings() -> None:
    verify_loaded_settings(lambda args: VALUES[args[3]] + "\n", "managed", "wg0")


@pytest.mark.parametrize("field", list(VALUES))
def test_mismatched_setting(field: str) -> None:
    values = VALUES | {field: "unexpected"}
    with pytest.raises(LifecycleError, match="Unexpected loaded VPN setting"):
        verify_loaded_settings(lambda args: values[args[3]], "managed", "wg0")
