"""! @brief Coordinate protected client startup without bypassing firewall checks."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from uuid import UUID

from .nft_forward_guard import OwnedForwardGuard
from .vpn_client_plan import ClientPlan
from .vpn_route_executor import RouteExecutionError, RouteExecutor


@dataclass(slots=True)
class ClientLifecycle:
    """! @brief Coordinate firewall, routing and tunnel operations under a shared lock."""

    firewall: OwnedForwardGuard
    routing: RouteExecutor
    lock: Callable[[], AbstractContextManager[None]]
    tunnel_start: Callable[[], None]
    tunnel_stop: Callable[[], None]
    tunnel_verify: Callable[[], None]

    def start(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Start a fresh protected client; retain guards on failure."""
        if not plan.firewall.protect_dns:
            raise ValueError("Protected activation requires DNS isolation")
        with self.lock():
            self.routing.require_unused(plan.table, plan.priority)
            self.firewall.install(plan.firewall, owner)
            self.routing.prepare(plan.commands)
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=False)
            self._activate(plan, owner)

    def resume(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Resume only from a verified protected inactive routing state."""
        if not plan.firewall.protect_dns:
            raise ValueError("Protected activation requires DNS isolation")
        with self.lock():
            self.firewall.verify(plan.firewall, owner)
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=False)
            self._activate(plan, owner)

    def _activate(self, plan: ClientPlan, owner: UUID) -> None:
        try:
            self.tunnel_start()
            self.tunnel_verify()
            self.firewall.verify(plan.firewall, owner)
            self.routing.activate_verified(
                plan.commands, plan.firewall, plan.routes, plan.table, plan.priority
            )
        except Exception:
            self.tunnel_stop()
            raise

    def stop(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Stop a verified active client without removing protective guards."""
        with self.lock():
            self.firewall.verify(plan.firewall, owner)
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=True)
            try:
                self.routing.deactivate(plan.commands)
            finally:
                self.tunnel_stop()
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=False)
            self.firewall.verify(plan.firewall, owner)

    def recover(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Reconcile verified routing to a protected inactive state."""
        if not plan.firewall.protect_dns:
            raise ValueError("Recovery requires DNS isolation")
        with self.lock():
            try:
                self.firewall.verify(plan.firewall, owner)
                try:
                    self.routing.verify(
                        plan.firewall, plan.routes, plan.table, plan.priority, active=False
                    )
                except RouteExecutionError:
                    self.routing.verify(
                        plan.firewall, plan.routes, plan.table, plan.priority, active=True
                    )
                    self.routing.deactivate(plan.commands)
            finally:
                self.tunnel_stop()
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=False)
            self.firewall.verify(plan.firewall, owner)
