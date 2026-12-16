"""! @brief Coordinate protected client startup without bypassing firewall checks."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from uuid import UUID

from .nft_forward_guard import OwnedForwardGuard
from .vpn_client_plan import ClientPlan
from .vpn_dhcp_runtime import DhcpRuntime
from .vpn_route_executor import RouteExecutor


@dataclass(slots=True)
class ClientLifecycle:
    """! @brief Coordinate firewall, routing and tunnel operations under a shared lock."""

    firewall: OwnedForwardGuard
    routing: RouteExecutor
    lock: Callable[[], AbstractContextManager[None]]
    tunnel_start: Callable[[], None]
    tunnel_stop: Callable[[], None]
    tunnel_verify: Callable[[], None]

    verify_plan: Callable[[ClientPlan], None] | None = None
    dhcp: DhcpRuntime | None = None

    def _verify_plan(self, plan: ClientPlan) -> None:
        if self.verify_plan is not None:
            self.verify_plan(plan)

    def start(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Start a fresh protected client; retain guards on failure.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        """
        if not plan.firewall.protect_dns:
            raise ValueError("Protected activation requires DNS isolation")
        with self.lock():
            self._verify_plan(plan)
            self.routing.require_unused(plan.table, plan.priority)
            self.firewall.install(plan.firewall, owner)
            self.routing.prepare(plan.commands)
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=False)
            if self.dhcp is not None:
                self.dhcp.prepare(plan, owner)
            self._activate(plan, owner)

    def resume(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Resume only from a verified protected inactive routing state.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        """
        if not plan.firewall.protect_dns:
            raise ValueError("Protected activation requires DNS isolation")
        with self.lock():
            self._verify_plan(plan)
            self.firewall.verify(plan.firewall, owner)
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=False)
            self._activate(plan, owner)

    def _activate(self, plan: ClientPlan, owner: UUID) -> None:
        routes_active = False
        try:
            if self.dhcp is not None:
                self.dhcp.store.verify(plan, owner)
            self.tunnel_start()
            self.tunnel_verify()
            self._verify_plan(plan)
            self.firewall.verify(plan.firewall, owner)
            self.routing.activate_verified(
                plan.commands, plan.firewall, plan.routes, plan.table, plan.priority
            )
            routes_active = True
            if self.dhcp is not None:
                self.dhcp.activate(plan, owner)
        except Exception:
            try:
                if self.dhcp is not None:
                    self.dhcp.stop()
            finally:
                try:
                    if routes_active:
                        self.routing.deactivate(plan.commands)
                        self.routing.verify(
                            plan.firewall, plan.routes, plan.table, plan.priority, active=False
                        )
                finally:
                    self.tunnel_stop()
            raise

    def stop(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Stop a verified active client without removing protective guards.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        """
        with self.lock():
            try:
                if self.dhcp is not None:
                    self.dhcp.stop()
                self.firewall.verify(plan.firewall, owner)
                self.routing.verify(
                    plan.firewall, plan.routes, plan.table, plan.priority, active=True
                )
                self.routing.deactivate(plan.commands)
            finally:
                self.tunnel_stop()
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=False)
            self.firewall.verify(plan.firewall, owner)

    def recover(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Reconcile verified routing to a protected inactive state.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        """
        if not plan.firewall.protect_dns:
            raise ValueError("Recovery requires DNS isolation")
        with self.lock():
            try:
                if self.dhcp is not None:
                    self.dhcp.stop()
                self.firewall.verify(plan.firewall, owner)
                self.routing.reconcile(
                    plan.commands, plan.firewall, plan.routes, plan.table, plan.priority
                )
            finally:
                self.tunnel_stop()
            self.routing.verify(plan.firewall, plan.routes, plan.table, plan.priority, active=False)
            self.firewall.verify(plan.firewall, owner)
