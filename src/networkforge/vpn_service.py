"""! @brief Run protected VPN supervision until shutdown."""

import signal
import subprocess
import sys
import time
from collections.abc import Callable
from threading import Event
from types import FrameType

from .nft_forward_guard import FirewallError
from .profile_lifecycle import LifecycleError
from .provisioning import ProvisioningError
from .vpn_client_plan import ClientPlan
from .vpn_client_runtime import ClientRuntime
from .vpn_health import HandshakeHealth, inspect_handshake
from .vpn_provisioning import VpnProvisioningError
from .vpn_route_executor import RouteExecutionError
from .vpn_supervisor import VpnSupervisor

RUNTIME_ERRORS = (
    FirewallError,
    LifecycleError,
    ProvisioningError,
    VpnProvisioningError,
    RouteExecutionError,
    OSError,
    subprocess.SubprocessError,
)


def isolate(runtime: ClientRuntime) -> None:
    """! @brief Stop hotspot and tunnel under the shared lock.

    @param runtime Managed client runtime.
    """
    coordinator = runtime.coordinator
    with coordinator.lock():
        try:
            if coordinator.dhcp is not None:
                coordinator.dhcp.stop()
        finally:
            coordinator.tunnel_stop()


def initialize(runtime: ClientRuntime, plan: ClientPlan) -> None:
    """! @brief Start fresh or recover an already verified owned guard.

    @param runtime Managed client runtime.
    @param plan Verified tunnel protection and routing plan.
    """
    coordinator = runtime.coordinator
    if not plan.firewall.protect_dns:
        raise ValueError("Protected activation requires DNS isolation")
    isolate(runtime)
    try:
        coordinator.firewall.verify(plan.firewall, runtime.owner)
    except FirewallError:
        # Exclusive creation refuses foreign or modified tables.
        coordinator.start(plan, runtime.owner)
    else:
        with coordinator.lock():
            coordinator._verify_plan(plan)
            try:
                coordinator.routing.require_unused(plan.table, plan.priority)
            except RouteExecutionError:
                fresh = False
            else:
                fresh = True
                coordinator.routing.prepare(plan.commands)
                coordinator.routing.verify(
                    plan.firewall, plan.routes, plan.table, plan.priority, active=False
                )
        if not fresh:
            coordinator.recover(plan, runtime.owner)
        with coordinator.lock():
            coordinator._verify_plan(plan)
            coordinator.firewall.verify(plan.firewall, runtime.owner)
            coordinator.routing.verify(
                plan.firewall, plan.routes, plan.table, plan.priority, active=False
            )
            if coordinator.dhcp is not None:
                coordinator.dhcp.prepare(plan, runtime.owner)
        coordinator.resume(plan, runtime.owner)


def recover_protection(runtime: ClientRuntime, plan: ClientPlan) -> None:
    """! @brief Restore a missing guard while isolated, then reconcile routing.

    @param runtime Managed client runtime.
    @param plan Verified tunnel protection and routing plan.
    """
    if not plan.firewall.protect_dns:
        raise ValueError("Recovery requires DNS isolation")
    isolate(runtime)
    coordinator = runtime.coordinator
    with coordinator.lock():
        coordinator._verify_plan(plan)
        try:
            coordinator.firewall.verify(plan.firewall, runtime.owner)
        except FirewallError:
            # Exclusive creation cannot replace an existing foreign or modified table.
            coordinator.firewall.install(plan.firewall, runtime.owner)
        coordinator.firewall.verify(plan.firewall, runtime.owner)
    coordinator.recover(plan, runtime.owner)
    with coordinator.lock():
        coordinator._verify_plan(plan)
        coordinator.firewall.verify(plan.firewall, runtime.owner)
        coordinator.routing.verify(
            plan.firewall, plan.routes, plan.table, plan.priority, active=False
        )
        if coordinator.dhcp is not None:
            coordinator.dhcp.prepare(plan, runtime.owner)


def run_service(
    runtime: ClientRuntime,
    plan: ClientPlan,
    interval: float = 5.0,
    *,
    health: Callable[[], HandshakeHealth] | None = None,
) -> None:
    """! @brief Initialize and supervise a protected client.

    @param runtime Managed client runtime.
    @param plan Verified tunnel protection and routing plan.
    @param interval Health polling interval in seconds.
    @param health Optional callback that inspects tunnel health.
    """
    if interval <= 0:
        raise ValueError("Polling interval must be positive")
    stopped = Event()

    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        stopped.set()

    supervisor = VpnSupervisor(
        health or (lambda: inspect_handshake(plan.firewall.tunnel_interface)),
        lambda: runtime.status(plan).traffic_protected,
        lambda: recover_protection(runtime, plan),
        lambda: runtime.coordinator.resume(plan, runtime.owner),
        lambda: isolate(runtime),
    )
    previous_term = signal.signal(signal.SIGTERM, request_stop)
    previous_int = signal.signal(signal.SIGINT, request_stop)
    try:
        initialize(runtime, plan)
        while not stopped.is_set():
            try:
                supervisor.tick(time.monotonic())
            except RUNTIME_ERRORS:
                print("VPN supervision operation failed", file=sys.stderr)
                isolate(runtime)
            stopped.wait(interval)
    finally:
        try:
            isolate(runtime)
            runtime.coordinator.recover(plan, runtime.owner)
        finally:
            signal.signal(signal.SIGTERM, previous_term)
            signal.signal(signal.SIGINT, previous_int)
