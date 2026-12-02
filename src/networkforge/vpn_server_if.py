"""! @brief Protocol-independent managed VPN server backend contract."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from .vpn_if import VpnState
from .vpn_server_config import VpnServerConfig


@dataclass(frozen=True, slots=True)
class VpnServerStatus:
    """! @brief Observed server state and verified access policy."""

    state: VpnState
    policy_verified: bool = False


class VpnServerIf(ABC):
    """! @brief Lifecycle contract for managed VPN servers."""

    @abstractmethod
    def install(self, config: VpnServerConfig) -> None:
        """! @brief Install an inactive server.
        @param config Server configuration.
        """

    @abstractmethod
    def start(self, config: VpnServerConfig) -> None:
        """! @brief Start a server only after access policy is installed.
        @param config Server configuration.
        """

    @abstractmethod
    def stop(self, config: VpnServerConfig) -> None:
        """! @brief Stop a managed server.
        @param config Server configuration.
        """

    @abstractmethod
    def remove(self, config: VpnServerConfig) -> None:
        """! @brief Remove an inactive managed server.
        @param config Server configuration.
        """

    @abstractmethod
    def get_status(self, config: VpnServerConfig) -> VpnServerStatus:
        """! @brief Inspect server state without modifying the host.
        @param config Server configuration.
        @return Observed server status.
        """
