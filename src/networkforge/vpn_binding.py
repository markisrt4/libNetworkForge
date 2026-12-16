"""! @brief Bind client planning to the installed private VPN configuration."""

from .profile_store import ProfileStore
from .vpn_client_plan import ClientPlan, plan_protected_client
from .vpn_config import VpnProfileConfig
from .vpn_provisioning import VpnProvisioningError, read_private_config
from .wireguard_config import parse_wireguard


def verify_client_plan(store: ProfileStore, config: VpnProfileConfig, plan: ClientPlan) -> None:
    """! @brief Reject plans inconsistent with the installed source snapshot.

    @param store Storage used by the administrative runtime.
    @param config Validated configuration for the operation.
    @param plan Verified tunnel protection and routing plan.
    """
    content = read_private_config(config.config_file)
    store.verify_vpn_content(config, content)
    expected = plan_protected_client(
        config, parse_wireguard(content), plan.firewall.lan_interface, plan.table, plan.priority
    )
    if expected != plan:
        raise VpnProvisioningError("VPN plan differs from installed configuration")
