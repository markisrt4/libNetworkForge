"""! @brief Serialize authorized physical radio plans inside a single broker."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from .nm_backend import LifecycleError
from .radio_discovery import RadioIdentity, qualify_interfaces
from .radio_inventory import SYSFS, Observation, Selector, address, capabilities, inventory
from .radio_topology import Policy, RadioPlan, plan_radios


def dedicated(mac: str, lan_mac: str, sysfs: Path = SYSFS, *, probe: bool = False) -> RadioPlan:
    """! @brief Bind operator-qualified permanent addresses to distinct radios.
    @param mac Station permanent address.
    @param lan_mac Management permanent address.
    @param sysfs Network class directory or synthetic fixture.
    @param probe Check advertised modes when acquiring ownership.
    @return Unique dedicated plan.
    """
    if sysfs == SYSFS:
        rows = inventory(sysfs, details=False)
    else:
        try:
            rows = tuple(
                Observation(
                    RadioIdentity(p.name, str((p / "phy80211").resolve(strict=True)), ""),
                    address((p / "address").read_text().strip()),
                )
                for p in sysfs.iterdir()
                if (p / "phy80211").exists()
            )
        except (OSError, UnicodeError, RuntimeError):
            raise LifecycleError("Adapter unavailable") from None
    sta = Selector(permanent=mac).resolve(rows).radio
    ap = Selector(permanent=lan_mac).resolve(rows).radio
    if sta.phy == ap.phy:
        raise LifecycleError("Upstream and local radios must differ")
    if probe and sysfs == SYSFS:
        for radio, mode in ((sta, "managed"), (ap, "AP")):
            modes = capabilities(radio).modes
            if modes and mode not in modes:
                raise LifecycleError("Assigned role unsupported by driver")
    return plan_radios(
        qualify_interfaces((sta, ap), frozenset({sta.name}), frozenset({ap.name})), Policy.DUAL
    )


class RadioCoordinator:
    """! @brief Hold a whole plan until its consumer confirms safe release."""

    def __init__(self) -> None:
        """! @brief Initialize a broker with no temporary owner.
        @param self Coordinator instance.
        """
        self._lock = Lock()
        self._held: RadioPlan | None = None
        self._quarantined = False

    @contextmanager
    def acquire(
        self, resolve: Callable[[], RadioPlan], confirm: Callable[[], bool]
    ) -> Iterator[RadioPlan]:
        """! @brief Quarantine a plan if final verification fails.
        @param self Broker coordinator.
        @param resolve Fresh qualified plan provider.
        @param confirm Verify that the operation has relinquished control.
        @return Exclusive operation scope.
        @exception LifecycleError On conflict or unconfirmed release.
        """
        with self._lock:
            if self._held is not None:
                raise LifecycleError("Radio busy or quarantined")
            plan = resolve()
            self._held = plan
        try:
            yield plan
        finally:
            try:
                if not confirm():
                    raise LifecycleError("Radio release unconfirmed")
            except BaseException:
                with self._lock:
                    self._quarantined = True
                raise
            with self._lock:
                self._held = None

    @property
    def quarantined(self) -> bool:
        """! @brief Inspect whether interrupted work requires reconciliation.
        @param self Broker coordinator.
        @return True only after failed release.
        """
        with self._lock:
            return self._quarantined

    def recover(self, resolve: Callable[[], RadioPlan], idle: Callable[[], bool]) -> None:
        """! @brief Reconcile a quarantined plan after independent idle confirmation.
        @param self Broker coordinator.
        @param resolve Fresh authorized role mapping.
        @param idle Check quiescence under the lifecycle lock.
        """
        with self._lock:
            if self._held is None or not self._quarantined:
                raise LifecycleError("Recovery refused")
            resolve()
            if not idle():
                raise LifecycleError("Recovery refused")
            self._held = None
            self._quarantined = False
