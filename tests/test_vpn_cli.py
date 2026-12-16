"""! @brief Verify VPN CLI dispatch without privileged networking."""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from networkforge.nft_forward_guard import FirewallError
from networkforge.platform_capabilities import PlatformCapabilities
from networkforge.router_config import RouterConfig
from networkforge.vpn_cli import main
from networkforge.vpn_if import VpnState, VpnStatus


def _bound_runtime(compose: MagicMock, config: object) -> MagicMock:
    runtime = compose.return_value
    runtime.tunnel.config = config
    return runtime


ARGS = [
    "--router-config",
    "/router.toml",
    "--config",
    "/wg.conf",
    "--name",
    "travel",
    "--dns",
    "10.0.0.1",
]


@pytest.fixture
def dependencies() -> Iterator[MagicMock]:
    """! @brief Supply isolated CLI dependencies."""
    with (
        patch("networkforge.vpn_cli.RouterConfig") as router,
        patch("networkforge.vpn_cli.read_private_config"),
        patch("networkforge.vpn_cli.parse_wireguard"),
        patch("networkforge.vpn_cli.plan_protected_client"),
        patch("networkforge.vpn_cli.render_dhcp_dns"),
        patch("networkforge.vpn_cli.ProfileLifecycle") as lifecycle,
        patch("networkforge.vpn_cli.compose_client") as compose,
        patch("networkforge.vpn_cli.service_lock"),
        patch("networkforge.vpn_backend.service_lock"),
        patch(
            "networkforge.vpn_cli.inspect_platform",
            return_value=PlatformCapabilities("linux", False, True, ()),
        ) as platform,
    ):
        config = RouterConfig.load(Path(__file__).resolve().parents[1] / "config/renegade.toml")
        router.load.return_value = config
        result = MagicMock()
        result.platform = platform
        result.lifecycle = lifecycle
        result.compose = compose
        compose.side_effect = lambda _lifecycle, config, *_args: _bound_runtime(compose, config)
        result.router = config
        yield result


def test_validate_does_not_create_runtime(dependencies: MagicMock) -> None:
    assert main(["validate", *ARGS]) == 0
    dependencies.platform.assert_not_called()
    dependencies.lifecycle.assert_not_called()


def test_requires_dedicated_host(dependencies: MagicMock) -> None:
    assert main(["start", *ARGS]) == 1
    dependencies.lifecycle.assert_not_called()


def test_requires_root(dependencies: MagicMock) -> None:
    dependencies.platform.return_value = PlatformCapabilities("linux", False, False, ())
    assert main(["start", *ARGS, "--dedicated-host"]) == 1
    dependencies.lifecycle.assert_not_called()


def test_rejects_shared_interfaces(dependencies: MagicMock) -> None:
    from dataclasses import replace

    config = dependencies.router
    dependencies.router = replace(
        config, wan=replace(config.wan, interface=config.lan_wifi.interface)
    )
    with patch("networkforge.vpn_cli.RouterConfig.load", return_value=dependencies.router):
        assert main(["validate", *ARGS]) == 1
    dependencies.lifecycle.assert_not_called()


def test_install_loads_both_profiles(dependencies: MagicMock) -> None:
    assert main(["install", *ARGS, "--dedicated-host"]) == 0
    assert dependencies.lifecycle.return_value.install.call_count == 2
    dependencies.compose.assert_not_called()


@pytest.mark.parametrize("action", ["resume", "recover"])
def test_dispatch(action: str, dependencies: MagicMock) -> None:
    assert main([action, *ARGS, "--dedicated-host"]) == 0
    runtime = dependencies.compose.return_value
    operation = getattr(runtime.coordinator, action)
    operation.assert_called_once()
    assert operation.call_args.args[1] == runtime.owner


@pytest.mark.parametrize("existing", [True, False])
def test_boot_guard_without_networkmanager(dependencies: MagicMock, existing: bool) -> None:
    with patch("networkforge.vpn_cli.OwnedForwardGuard") as guard:
        if not existing:
            guard.return_value.verify.side_effect = FirewallError("missing")
        assert main(["boot-guard", *ARGS, "--dedicated-host"]) == 0
        dependencies.platform.assert_called_once_with(("nft",))
        assert guard.return_value.install.call_count == int(not existing)
        dependencies.lifecycle.assert_not_called()
        dependencies.compose.assert_not_called()


def test_boot_guard_refuses_unverified_table(dependencies: MagicMock) -> None:
    with patch("networkforge.vpn_cli.OwnedForwardGuard") as guard:
        guard.return_value.verify.side_effect = FirewallError("foreign")
        guard.return_value.install.side_effect = FirewallError("occupied")
        assert main(["boot-guard", *ARGS, "--dedicated-host"]) == 1
        dependencies.lifecycle.assert_not_called()


@pytest.mark.parametrize(
    "capabilities",
    [
        PlatformCapabilities("android", True, True, ()),
        PlatformCapabilities("linux", False, True, ("nft",)),
    ],
)
def test_rejects_unsupported_platform(
    dependencies: MagicMock, capabilities: PlatformCapabilities
) -> None:
    dependencies.platform.return_value = capabilities
    assert main(["start", *ARGS, "--dedicated-host"]) == 1
    dependencies.lifecycle.assert_not_called()


def test_start_uses_guarded_initialization(dependencies: MagicMock) -> None:
    with patch("networkforge.vpn_backend.initialize") as initialize:
        assert main(["start", *ARGS, "--dedicated-host"]) == 0
        initialize.assert_called_once()
        assert initialize.call_args.args[0] is dependencies.compose.return_value
        dependencies.compose.return_value.coordinator.start.assert_not_called()


def test_stop_uses_protected_recovery(dependencies: MagicMock) -> None:
    assert main(["stop", *ARGS, "--dedicated-host"]) == 0
    runtime = dependencies.compose.return_value
    runtime.coordinator.recover.assert_called_once()
    runtime.coordinator.stop.assert_not_called()


def test_status_uses_public_backend(
    dependencies: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    runtime = dependencies.compose.return_value
    runtime.status.return_value = VpnStatus(VpnState.INACTIVE, traffic_protected=True)
    assert main(["status", *ARGS, "--dedicated-host"]) == 0
    assert '"traffic_protected": true' in capsys.readouterr().out
    runtime.status.assert_called_once()


def test_openvpn_supervise_uses_shared_coordinator(dependencies: MagicMock) -> None:
    with (
        patch("networkforge.vpn_cli.parse_openvpn_client"),
        patch("networkforge.vpn_cli.compose_openvpn_client") as compose,
        patch("networkforge.vpn_cli.run_service") as serve,
    ):
        assert (
            main(
                [
                    "supervise",
                    *ARGS,
                    "--dedicated-host",
                    "--protocol",
                    "openvpn",
                    "--openvpn-address",
                    "10.79.0.2",
                ]
            )
            == 0
        )
        dependencies.platform.assert_called_once_with(("nmcli", "ip", "nft", "openvpn"))
        serve.assert_called_once()
        assert serve.call_args.args[0] is compose.return_value
        assert serve.call_args.kwargs["health"].__self__ is compose.call_args.args[1]
        dependencies.compose.assert_not_called()
