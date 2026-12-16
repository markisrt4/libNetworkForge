"""! @brief VPN backend interface and runtime status."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from .vpn_config import VpnProfileConfig


class VpnState(str, Enum):
    """! @brief Observed VPN connection state."""

    UNKNOWN = "unknown"
    INACTIVE = "inactive"
    CONNECTING = "connecting"
    ACTIVE = "active"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class VpnStatus:
    """! @brief Observed connection state and independently verified protection."""

    state: VpnState
    traffic_protected: bool = False


class VpnIf(ABC):
    """! @brief Contract for managed VPN profile backends."""

    @abstractmethod
    def install(self, config: VpnProfileConfig) -> None:
        """! @brief Install an inactive managed VPN profile.
        @param config VPN profile configuration.
        @param self Instance performing the operation.
        """

    @abstractmethod
    def start(self, config: VpnProfileConfig) -> None:
        """! @brief Activate a managed VPN profile.
        @param config VPN profile configuration.
        @param self Instance performing the operation.
        """

    @abstractmethod
    def stop(self, config: VpnProfileConfig) -> None:
        """! @brief Deactivate a managed VPN profile.
        @param config VPN profile configuration.
        @param self Instance performing the operation.
        """

    @abstractmethod
    def remove(self, config: VpnProfileConfig) -> None:
        """! @brief Remove an inactive managed VPN profile.
        @param config VPN profile configuration.
        @param self Instance performing the operation.
        """

    @abstractmethod
    def get_status(self, config: VpnProfileConfig) -> VpnStatus:
        """! @brief Inspect runtime state without changing it.
        @param config VPN profile configuration.
        @param self Instance performing the operation.
        @return Observed VPN status.
        """
