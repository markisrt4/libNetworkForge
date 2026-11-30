"""! @brief Coordinate DHCP configuration with managed hotspot activation."""

from collections.abc import Callable
from typing import Generic, Protocol, TypeVar
from dataclasses import dataclass
from uuid import UUID

from .dhcp_config import DhcpConfigError

ConfigT = TypeVar("ConfigT")
ConfigT_contra = TypeVar("ConfigT_contra", contravariant=True)


class DhcpStoreIf(Protocol[ConfigT_contra]):
    """! @brief Storage contract for DHCP configuration."""

    def install(self, plan: ConfigT_contra, owner: UUID) -> object:
        """! @brief Install owned configuration."""
        ...

    def verify(self, plan: ConfigT_contra, owner: UUID) -> None:
        """! @brief Verify owned configuration."""
        ...



@dataclass(slots=True)
class DhcpRuntime(Generic[ConfigT]):
    """! @brief Stage DHCP only while the managed hotspot is inactive."""

    store: DhcpStoreIf[ConfigT]
    is_active: Callable[[], bool]
    start_hotspot: Callable[[], None]
    stop_hotspot: Callable[[], None]

    def prepare(self, plan: ConfigT, owner: UUID) -> None:
        """! @brief Install and verify DNS configuration before hotspot startup."""
        if self.is_active():
            raise DhcpConfigError("Stop hotspot before staging DHCP")
        self.store.install(plan, owner)
        self.store.verify(plan, owner)

    def activate(self, plan: ConfigT, owner: UUID) -> None:
        """! @brief Start hotspot after caller establishes required network policy."""
        self.store.verify(plan, owner)
        if not self.is_active():
            self.start_hotspot()
        if not self.is_active():
            raise DhcpConfigError("Managed hotspot did not activate")
        self.store.verify(plan, owner)

    def stop(self) -> None:
        """! @brief Stop hotspot without removing DHCP configuration."""
        self.stop_hotspot()
        if self.is_active():
            raise DhcpConfigError("Managed hotspot remains active")
