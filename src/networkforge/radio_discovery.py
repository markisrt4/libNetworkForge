"""! @brief Read-only Linux wireless interface inventory."""

from dataclasses import dataclass
from pathlib import Path

from .nm_backend import LifecycleError
from .radio_topology import RadioInterface


@dataclass(frozen=True)
class RadioIdentity:
    """! @brief Observed interface and physical device path."""

    name: str
    phy: str
    device: str


def discover_radios(sysfs: Path = Path("/sys/class/net")) -> tuple[RadioIdentity, ...]:
    """! @brief Enumerate existing wireless interfaces without changing their state.

    @param sysfs Linux network interface directory.
    @return Observed wireless identities ordered by interface name.
    @exception LifecycleError If a wireless identity cannot be resolved.
    """
    result: list[RadioIdentity] = []
    try:
        for interface in sorted(sysfs.iterdir()):
            phy = interface / "phy80211"
            if not phy.is_symlink():
                continue
            physical = phy.resolve(strict=True)
            device = (physical / "device").resolve(strict=True)
            result.append(RadioIdentity(interface.name, str(physical), str(device)))
    except (OSError, RuntimeError):
        raise LifecycleError("Wireless inventory unavailable") from None
    return tuple(result)


def qualify_interfaces(
    identities: tuple[RadioIdentity, ...],
    station_names: frozenset[str],
    ap_names: frozenset[str],
    concurrent_devices: frozenset[str] = frozenset(),
) -> tuple[RadioInterface, ...]:
    """! @brief Combine observations with explicitly supplied role qualification.

    @param identities Observed wireless interfaces.
    @param station_names Interfaces qualified for station operation.
    @param ap_names Interfaces qualified for access point operation.
    @param concurrent_devices Physical device paths qualified for concurrency.
    @return Inventory suitable for the pure topology planner.
    @exception LifecycleError If qualification refers to absent hardware.
    """
    names = {item.name for item in identities}
    devices = {item.device for item in identities}
    if not (station_names | ap_names) <= names or not concurrent_devices <= devices:
        raise LifecycleError("Radio qualification does not match inventory")
    return tuple(
        RadioInterface(
            item.name,
            item.phy,
            station=item.name in station_names,
            access_point=item.name in ap_names,
            concurrent_qualified=item.device in concurrent_devices,
        )
        for item in identities
    )
