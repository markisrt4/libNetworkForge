"""! @brief Dedicated upstream Wi-Fi transactions over NetworkManager's system bus."""

import importlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Any, Protocol
from uuid import UUID, uuid4

from .atomic_files import write_private_no_replace
from .keyfile_store import KeyfileStore
from .nm_backend import LifecycleError, NetworkManagerBackend, require_active_interface
from .upstream_wifi import UpstreamAdapter

NM = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
WIFI = "802-11-wireless"
SEC = WIFI + "-security"
MODES = {"WPA2": "wpa-psk", "WPA3": "sae", "WPA2 WPA3": "sae", "--": "open", "": "open"}


@dataclass(frozen=True)
class Join:
    """! @brief Validated personal or open network request, never log the secret."""

    name: str
    mode: str
    password: str = field(default="", repr=False)
    hidden: bool = False

    def __post_init__(self) -> None:
        """! @brief Validate network and credential constraints before staging.
        @param self Requested Wi-Fi connection.
        @exception ValueError If the network or credential is invalid.
        """
        if not (
            self.name.isprintable()
            and 1 <= len(self.name.encode()) <= 32
            and self.mode in ("open", "wpa-psk", "sae")
            and (
                not self.password
                if self.mode == "open"
                else self.password.isprintable()
                and (8 if self.mode == "wpa-psk" else 1) <= len(self.password.encode()) <= 63
            )
        ):
            raise ValueError("invalid_network")


class Radio(Protocol):
    """! @brief Nonblocking activation with explicit commit and compensation."""

    def activate(self, uid: str) -> None:
        """! @brief Request association.
        @param self Radio instance.
        @param uid Authorized profile UUID.
        """
        ...

    def state(self, uid: str) -> tuple[int, int]:
        """! @brief Inspect the dedicated device.
        @param self Radio instance.
        @param uid Expected UUID.
        @return NetworkManager device state and reason.
        """
        ...

    def finish(self, uid: str) -> None:
        """! @brief Commit a verified activation.
        @param self Radio instance.
        @param uid Expected UUID.
        """
        ...

    def rollback(self, uid: str, previous: str | None) -> None:
        """! @brief Compensate a failed activation.
        @param self Radio instance.
        @param uid Attempted UUID.
        @param previous Previously active managed UUID.
        """
        ...


def associate(
    radio: Radio, uid: str, previous: str | None, cancel: Event, timeout: float = 45
) -> None:
    """! @brief Wait for activation without inferring internet reachability.
    @param radio Dedicated adapter.
    @param uid Requested profile.
    @param previous Rollback profile.
    @param cancel Cooperative cancellation flag.
    @param timeout Monotonic association budget in seconds.
    """
    deadline = time.monotonic() + timeout
    try:
        if cancel.is_set():
            raise LifecycleError("cancelled")
        radio.activate(uid)
        while time.monotonic() < deadline:
            if cancel.wait(0.35):
                raise LifecycleError("cancelled")
            state, reason = radio.state(uid)
            if state == 100:
                if cancel.is_set():
                    raise LifecycleError("cancelled")
                radio.finish(uid)
                return
            if state in (30, 120):
                raise LifecycleError(
                    {
                        5: "address_failed",
                        15: "address_failed",
                        7: "credentials_needed",
                        53: "not_found",
                    }.get(reason, "unable_to_connect")
                )
        raise LifecycleError("timeout")
    except Exception:
        radio.rollback(uid, previous)
        raise


class Wireless(NetworkManagerBackend):
    """! @brief Restricted D-Bus adapter. Call under the shared keyfile lock."""

    def __init__(self, adapter: UpstreamAdapter, registry: Path, lan_uuid: str) -> None:
        """! @brief Bind root-owned registry and protected connection.
        @param self Wireless instance.
        @param adapter Authorized permanent addresses.
        @param registry Private directory of issued UUIDs.
        @param lan_uuid Protected AP UUID.
        """
        super().__init__()
        self.adapter = adapter
        self.registry = registry
        self.lan = str(UUID(lan_uuid))
        self.db = importlib.import_module("dbus")
        self.bus = self.db.SystemBus(private=True)
        self.manager = self._interface(ROOT, "")
        self.settings = self._interface(ROOT + "/Settings", ".Settings")
        self.pending = ""
        self.store = KeyfileStore()

    def released(self) -> bool:
        """! @brief Check for unresolved trial state before releasing operation ownership.
        @param self Current transaction.
        @return Whether no unsaved trial remains.
        """
        if self.pending:
            return False
        self.current()
        return True

    def reconcile(self) -> bool:
        """! @brief Clean interrupted managed trials under exclusive lifecycle ownership.
        @param self Reconnected device with fresh runtime identity.
        @return Whether the current profile is absent or verified and persistent.
        """
        self.current()
        for uid in self._uuids():
            if uid == self.lan or str(UUID(uid)) != uid:
                continue
            marker = self.registry / uid
            if not marker.is_file() or marker.is_symlink() or self._persisted(uid):
                continue
            profile, _ = self._owned(uid)
            # Unsaved also covers externally modified persistent connections.
            path = self.settings.GetConnectionByUuid(uid, timeout=3)
            props = self.db.Interface(
                self.bus.get_object(NM, path, introspect=False), "org.freedesktop.DBus.Properties"
            )
            if props.Get(
                NM + ".Settings.Connection", "Filename", timeout=3
            ) != "" or profile.GetSettings(timeout=3)["connection"].get("autoconnect", True):
                raise LifecycleError("Ambiguous trial ownership")
            self.remove(uid, True)
        active = self.current()
        return active is None or self._persisted(active)

    def _interface(self, path: str, suffix: str) -> Any:
        return self.db.Interface(self.bus.get_object(NM, path, introspect=False), NM + suffix)

    def _device(self) -> str:
        self.adapter.verify()
        require_active_interface(
            self._active_devices(), self.lan, self.adapter.lan_interface, error="local_unavailable"
        )
        return str(self.manager.GetDeviceByIpIface(self.adapter.interface, timeout=3))

    def _profile(self, uid: str) -> Any:
        if (
            str(UUID(uid)) != uid
            or uid == self.lan
            or (self.registry / uid).is_symlink()
            or not (self.registry / uid).is_file()
        ):
            raise LifecycleError("unmanaged")
        path = self.settings.GetConnectionByUuid(uid, timeout=3)
        return self._interface(path, ".Settings.Connection")

    def _owned(self, uid: str) -> tuple[Any, str]:
        profile = self._profile(uid)
        config = profile.GetSettings(timeout=3)
        conn = config["connection"]
        wifi = config[WIFI]
        record = json.loads((self.registry / uid).read_text())
        security = config.get(SEC, {})
        if (
            conn["uuid"] != uid
            or conn["id"] != "NetworkForge-" + uid
            or conn["type"] != WIFI
            or conn.get("interface-name")
            != (None if record.get("binding") == "permanent" else self.adapter.interface)
            or wifi["mode"] != "infrastructure"
            or bytes(wifi["mac-address"]).hex(":") != self.adapter.mac.lower()
            or bytes(wifi["ssid"]).decode() != record["name"]
            or security.get("key-mgmt", "open") != record["mode"]
            or (record["mode"] != "open" and list(security.get("proto", [])) != ["rsn"])
        ):
            raise LifecycleError("unmanaged")
        return profile, bytes(wifi["ssid"]).decode()

    def _persisted(self, uid: str) -> bool:
        path = self.settings.GetConnectionByUuid(uid, timeout=3)
        profile = self.bus.get_object(NM, path, introspect=False)
        props = self.db.Interface(profile, "org.freedesktop.DBus.Properties")
        return not props.Get(NM + ".Settings.Connection", "Unsaved", timeout=3)

    def saved(self) -> dict[str, str]:
        """! @brief Enumerate authorized profiles.
        @param self Wireless instance.
        @return UUID to display name mapping.
        """
        return {
            uid: self._owned(uid)[1]
            for uid in self._uuids()
            if uid == str(UUID(uid))
            and (self.registry / uid).is_file()
            and uid != self.pending
            and self._persisted(uid)
        }

    def current(self) -> str | None:
        """! @brief Reject any other owner of the upstream radio.
        @param self Wireless instance.
        @return Active managed UUID or None.
        """
        self._device()
        active = self._active_devices()
        ids = [uid for uid, devices in active.items() if self.adapter.interface in devices]
        if not ids:
            return None
        if len(ids) != 1:
            raise LifecycleError("ambiguous")
        self._owned(ids[0])
        require_active_interface(active, ids[0], self.adapter.interface, error="ambiguous")
        return ids[0]

    def stage(self, join: Join) -> str:
        """! @brief Create an unsaved, non-autoconnecting trial on D-Bus.
        @param self Wireless instance.
        @param join Validated settings.
        @return New managed UUID.
        """
        self._device()
        uid = str(uuid4())
        d = self.db
        config: dict[str, dict[str, object]] = {
            "connection": {
                "uuid": uid,
                "id": "NetworkForge-" + uid,
                "type": WIFI,
                "autoconnect": False,
            },
            WIFI: {
                "ssid": d.ByteArray(join.name.encode()),
                "mac-address": d.ByteArray(bytes.fromhex(self.adapter.mac.replace(":", ""))),
                "mode": "infrastructure",
                "hidden": join.hidden,
            },
            "ipv4": {"method": "auto", "route-metric": d.Int64(600)},
            "ipv6": {"method": "auto", "route-metric": d.Int64(600)},
        }
        if join.mode != "open":
            config[SEC] = {
                "key-mgmt": join.mode,
                "proto": d.Array(["rsn"], signature="s"),
                "psk": join.password,
            }
            if join.mode == "sae":
                config[SEC]["pmf"] = d.Int32(3)
        write_private_no_replace(
            self.registry / uid,
            json.dumps({"name": join.name, "mode": join.mode, "binding": "permanent"}),
            prefix=".trial-",
        )
        self.pending = uid
        try:
            self.settings.AddConnectionUnsaved(d.Dictionary(config, signature="sa{sv}"), timeout=5)
        except self.db.DBusException:
            # A lost reply does not establish whether the daemon created the trial.
            if uid in self._uuids():
                self.remove(uid, True)
            else:
                (self.registry / uid).unlink()
                self.pending = ""
            raise LifecycleError("unable_to_connect") from None
        return uid

    def activate(self, uid: str) -> None:
        """! @brief Activate only on the verified device.
        @param self Wireless instance.
        @param uid Managed UUID.
        """
        self._owned(uid)
        path = self.settings.GetConnectionByUuid(uid, timeout=3)
        obj = self.db.ObjectPath
        self.manager.ActivateConnection(obj(path), obj(self._device()), obj("/"), timeout=5)

    def state(self, uid: str) -> tuple[int, int]:
        """! @brief Query state without logging D-Bus errors.
        @param self Wireless instance.
        @param uid Expected profile.
        @return Device state and reason.
        """
        device = self.bus.get_object(NM, self._device(), introspect=False)
        state, reason = self.db.Interface(device, "org.freedesktop.DBus.Properties").Get(
            NM + ".Device", "StateReason", timeout=3
        )
        if state == 100 and self.current() != uid:
            return 40, 0
        return int(state), int(reason)

    def finish(self, uid: str) -> None:
        """! @brief Save only after successful activation.
        @param self Wireless instance.
        @param uid Activated UUID.
        """
        if self.current() != uid:
            raise LifecycleError("changed")
        if self.pending == uid:
            profile, _ = self._owned(uid)
            data = profile.GetSettings(timeout=3)
            if SEC in data:
                data[SEC].update(profile.GetSecrets(SEC, timeout=3)[SEC])
            data["connection"]["autoconnect"] = self.db.Boolean(True)
            profile.Update(data, timeout=5)
            self.pending = ""

    def remove(self, uid: str, forget: bool) -> None:
        """! @brief Disconnect or delete only an authorized connection.
        @param self Wireless instance.
        @param uid Managed UUID.
        @param forget Delete after deactivation.
        """
        profile, _ = self._owned(uid)
        if self.current() == uid:
            self.deactivate(uid, error="disconnect_failed")
        if forget:
            self._device()
            if uid in self._uuids(active=True):
                raise LifecycleError("busy")
            profile.Delete(timeout=5)
            (self.registry / uid).unlink()
            if self.pending == uid:
                self.pending = ""
        self._device()

    def rollback(self, uid: str, previous: str | None) -> None:
        """! @brief Restore the last authorized connection.
        @param self Wireless instance.
        @param uid Failed UUID.
        @param previous Prior UUID.
        """
        if previous == uid and self.current() == uid:
            return
        if uid == self.pending or self.current() == uid:
            self.remove(uid, uid == self.pending)
        if previous and self.current() is None:
            self.activate(previous)

    def connectivity(self, interface: str) -> int:
        """! @brief Read cached NM evidence without forcing a probe.
        @param self Wireless instance.
        @param interface Operator-configured device.
        @return IPv4 connectivity enum.
        """
        path = self.manager.GetDeviceByIpIface(interface, timeout=3)
        device = self.bus.get_object(NM, path, introspect=False)
        return int(
            self.db.Interface(device, "org.freedesktop.DBus.Properties").Get(
                NM + ".Device", "Ip4Connectivity", timeout=3
            )
        )

    def metric(self, uid: str, value: int) -> None:
        """! @brief Apply a transient metric only to an owned active profile.
        @param self Wireless instance.
        @param uid Expected upstream UUID.
        @param value Requested metric.
        """
        if value not in (50, 600) or self.current() != uid:
            raise LifecycleError("changed")
        device = self._interface(self._device(), ".Device")
        flags = self.db.UInt32(0)
        settings, version = device.GetAppliedConnection(flags, timeout=3)
        if settings["connection"]["uuid"] != uid:
            raise LifecycleError("changed")
        settings["ipv4"]["route-metric"] = self.db.Int64(value)
        device.Reapply(settings, version, flags, timeout=5)
        if self.current() != uid:
            raise LifecycleError("changed")

    def associated(self) -> bool:
        """! @brief Observe Wi-Fi independent of IP configuration.
        @param self Wireless instance.
        @return Whether NetworkManager reports a current access point.
        """
        device = self.bus.get_object(NM, self._device(), introspect=False)
        ap = self.db.Interface(device, "org.freedesktop.DBus.Properties").Get(
            NM + ".Device.Wireless", "ActiveAccessPoint", timeout=3
        )
        return bool(ap and ap != "/")
