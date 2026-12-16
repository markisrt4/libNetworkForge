"""! @brief Router control interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from .router_status import RouterStatus


class RouterIf(ABC):
    """! @brief Interface implemented by router management backends."""

    @abstractmethod
    def start_router(self) -> None:
        """! @brief Start the router connection.

        @param self RouterIf instance.
        """

    @abstractmethod
    def stop_router(self) -> None:
        """! @brief Stop the router connection.

        @param self RouterIf instance.
        """

    @abstractmethod
    def restart_router(self) -> None:
        """! @brief Restart the router connection.

        @param self RouterIf instance.
        """

    @abstractmethod
    def get_status(self) -> RouterStatus:
        """! @brief Return the current router status.

        @return Current router status.
        @param self RouterIf instance.
        """

    def is_running(self) -> bool:
        """! @brief Return whether the router connection is active.

        @return Whether the router is active.
        @param self RouterIf instance.
        """

        return self.get_status().running
