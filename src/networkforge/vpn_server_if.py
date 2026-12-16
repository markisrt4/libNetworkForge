"""! @brief Protocol-independent managed VPN server backend contract."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from .vpn_if import VpnState


@dataclass(frozen=True, slots=True)
class VpnServerStatus:
    """! @brief Observed server state and verified access policy."""

    state: VpnState
    policy_verified: bool = False


class VpnServerIf(ABC):
    """! @brief Lifecycle contract for a managed VPN server bound to its desired configuration."""

    @abstractmethod
    def install(self) -> None:
        """! @brief Install an inactive server.

        @param self Instance performing the operation.
        """

    @abstractmethod
    def start(self) -> None:
        """! @brief Start a server only after access policy is installed.

        @param self Instance performing the operation.
        """

    @abstractmethod
    def stop(self) -> None:
        """! @brief Stop a managed server.

        @param self Instance performing the operation.
        """

    @abstractmethod
    def remove(self) -> None:
        """! @brief Remove an inactive managed server.

        @param self Instance performing the operation.
        """

    @abstractmethod
    def get_status(self) -> VpnServerStatus:
        """! @brief Inspect server state without modifying the host.
        @param self Instance performing the operation.
        @return Observed server status.
        """
