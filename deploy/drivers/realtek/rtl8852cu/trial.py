"""Renegade lab only. Run a temporary shared-channel trial with timed restoration."""

import fcntl
import importlib
import json
import os
import re
import subprocess
import sys
import time
from functools import cache
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
from typing import Any

RUN = Path("/run/impact-scc")
STATE = RUN / "state.json"
ART = Path("/var/lib/networkforge/driver-trials/8852cu-scc")
MODULE = "8852cu-scc-trial.ko"
NM = "org.freedesktop.NetworkManager"
WIFI = "802-11-wireless"
SEC = WIFI + "-security"
MGMT, AP, STA = "wlan0", "wlan1", "wlan2"
NET = Path("/sys/class/net")
CONFIG = Path("/proc/net/rtl8852cu/drv_cfg")
LOADED = Path("/sys/module/8852cu")
PROBE = "192.0.2.1"  # Local route lookup only. No packets sent.


def require(ok: object, message: str) -> None:
    if not ok:
        raise RuntimeError(message)


def run(*args: str, optional: bool = False) -> str:
    p = subprocess.run(args, capture_output=True, text=True, timeout=40, check=False)
    if p.returncode:
        if optional:
            return ""
        raise RuntimeError("Command failed: " + " ".join(args[:2]))
    return p.stdout.strip()


def field(dev: str, key: str) -> str:
    return run("nmcli", "-e", "no", "-g", key, "device", "show", dev)


def ap_autoconnect() -> str:
    """Read the device property rather than an unsupported nmcli field."""
    db = importlib.import_module("dbus")
    try:
        bus = db.SystemBus()
        manager = db.Interface(bus.get_object(NM, "/org/freedesktop/NetworkManager"), NM)
        device = bus.get_object(NM, manager.GetDeviceByIpIface(AP, timeout=4))
        props = db.Interface(device, "org.freedesktop.DBus.Properties")
        return "yes" if props.Get(NM + ".Device", "Autoconnect", timeout=4) else "no"
    except db.DBusException:
        raise RuntimeError("Cannot read AP autoconnect setting") from None


def active(dev: str) -> str:
    return field(dev, "GENERAL.CON-UUID")


def route(peer: str, *extra: str) -> dict[str, Any]:
    result = json.loads(run("ip", "-j", "-4", "route", "get", peer, *extra))
    require(len(result) == 1, "Ambiguous route")
    return dict(result[0])


def management(s: dict[str, str]) -> None:
    dev = s.get("management", MGMT)
    path = route(s["peer"])
    require(
        path.get("dev") == dev
        and path.get("prefsrc") == s["local"]
        and not path.get("gateway")
        and active(dev) == (s["management_uuid"] if "management" in s else s["original_sta"]),
        "SSH path changed",
    )


def channel(dev: str) -> tuple[str, int]:
    m = re.search(r"\bchannel (\d+) \((\d+) MHz\)", run("iw", "dev", dev, "info"))
    require(m is not None, "Missing channel")
    if m is None:
        raise ValueError
    ch, freq = map(int, m.groups())
    require(
        (1 <= ch <= 11 and freq == 2407 + 5 * ch)
        or (ch in (36, 40, 44, 48) and freq == 5000 + 5 * ch),
        "Trial supports 2.4 GHz channels 1-11 or 5 GHz 36-48",
    )
    return ("bg" if freq < 3000 else "a", ch)


def trusted(path: Path) -> None:
    st = path.lstat()
    require(
        path.resolve(strict=True) == path and st.st_uid == 0 and not st.st_mode & 0o022,
        "Unsafe path " + str(path),
    )


def verify_module() -> list[str]:
    for folder in (ART, *ART.parents):
        trusted(folder)
    for name in ("SHA256SUMS", MODULE, "manifest.txt", "build.log"):
        trusted(ART / name)
        require((ART / name).is_file(), "Expected regular artifact")
    sums = (ART / "SHA256SUMS").read_text().splitlines()
    for name in (MODULE, "manifest.txt", "build.log"):
        require(
            sha256((ART / name).read_bytes()).hexdigest() + "  " + name in sums, "Checksum mismatch"
        )
    module = str(ART / MODULE)
    require(
        os.uname().machine == "aarch64"
        and os.uname().release in ("6.12.73-forge-foundation-r1", "6.12.73-forge-foundation-r2"),
        "Wrong target kernel",
    )
    for key, expected in (
        ("networkforge_trial", "scc2"),
        ("name", "8852cu"),
        ("vermagic", run("modinfo", "-F", "vermagic", "8852cu")),
    ):
        require(run("modinfo", "-F", key, module) == expected, "Wrong module " + key)
    options = []
    for line in run("modprobe", "-c").splitlines():
        if line.startswith("options 8852cu "):
            options.extend(line.split()[2:])
    require(
        options and all(re.fullmatch(r"rtw_[a-zA-Z0-9_]+=[a-zA-Z0-9_,-]+", v) for v in options),
        "Check module options",
    )
    return options


def profile(uid: str) -> Any:
    db = importlib.import_module("dbus")
    bus = db.SystemBus()
    settings = db.Interface(
        bus.get_object(NM, "/org/freedesktop/NetworkManager/Settings"), NM + ".Settings"
    )
    return db.Interface(
        bus.get_object(NM, settings.GetConnectionByUuid(uid, timeout=4)),
        NM + ".Settings.Connection",
    )


def _temporary(s: dict[str, str], role: str, create: bool) -> None:
    """Copy only the two reviewed roles. Keep PSKs inside the local system bus."""
    db = importlib.import_module("dbus")
    original = profile(s["original_" + role])
    data = original.GetSettings(timeout=4)
    ap = role == "ap"
    wifi = data[WIFI]
    require(
        wifi.get("mode", "infrastructure") == ("ap" if ap else "infrastructure")
        and data[SEC]["key-mgmt"] == "wpa-psk"
        and data["ipv4"]["method"] == ("shared" if ap else "auto"),
        "Expected personal Wi-Fi and shared AP",
    )
    require(
        not data["connection"].get("master") and not data["connection"].get("secondaries"),
        "Unsupported profile dependencies",
    )
    if "management" in s:
        require(
            data["connection"]["uuid"] == s["original_" + role]
            and data["connection"]["type"] == WIFI,
            "Unexpected source profile",
        )
        require(
            not data["ipv4"].get("routing-rules") and not data["ipv4"].get("route-data"),
            "Profile contains custom routes",
        )
    if "management" in s and not ap:
        require(
            not data["connection"].get("autoconnect", True) and not wifi.get("hidden", False),
            "Use a visible non-autoconnect station profile",
        )
    secret = original.GetSecrets(SEC, timeout=4)[SEC]["psk"]
    require(secret, "System-owned PSK required")
    if not create:
        return
    data[SEC]["psk"] = secret
    data[SEC]["psk-flags"] = db.UInt32(0)
    data["connection"].update(
        {
            "id": "impact-lab-" + s[role],
            "uuid": s[role],
            "interface-name": s.get(role + "_dev", AP if ap else STA),
            "autoconnect": db.Boolean(False),
        }
    )
    if "management" in s:
        for key in (
            "mac-address",
            "cloned-mac-address",
            "generate-mac-address-mask",
            "bssid",
            "band",
            "channel",
            "channel-width",
        ):
            wifi.pop(key, None)
        data.pop("match", None)
    if ap or "management" not in s:
        wifi["band"] = s["band"]
        wifi["channel"] = db.UInt32(int(s["channel"]))
    if ap:
        wifi.pop("channel-width", None)
    else:
        wifi.pop("mac-address", None)
        wifi.pop("cloned-mac-address", None)
        if "bssid" in s:
            wifi["bssid"] = db.ByteArray(bytes.fromhex(s["bssid"].replace(":", "")))
        data["ipv4"] = db.Dictionary(
            {
                "method": "auto",
                "route-metric": db.Int64(int(s["metric"]) + 100),
                "ignore-auto-routes": db.Boolean(True),
                "ignore-auto-dns": db.Boolean(True),
                "never-default": db.Boolean(True),
                "may-fail": db.Boolean(False),
            },
            signature="sv",
        )
    data["ipv6"] = db.Dictionary({"method": "disabled"}, signature="sv")
    settings = db.Interface(
        db.SystemBus().get_object(NM, "/org/freedesktop/NetworkManager/Settings"), NM + ".Settings"
    )
    settings.AddConnectionUnsaved(data, timeout=5)


def temporary(s: dict[str, str], role: str, create: bool) -> None:
    db = importlib.import_module("dbus")
    try:
        _temporary(s, role, create)
    except (db.DBusException, KeyError, TypeError) as exc:
        raise RuntimeError(
            f"NetworkManager {role} profile failure ({type(exc).__name__}). Check system-owned WPA2 credentials and python3-dbus."
        ) from None


def roles(count: int) -> bool:
    return CONFIG.exists() and f"CONFIG_IFACE_NUMBER = {count}" in CONFIG.read_text().splitlines()


def preflight(ssh: str, wired: dict[str, str] | None = None) -> dict[str, str]:
    return dict(lab_helper().preflight(ssh, wired))


def up(uid: str, dev: str) -> None:
    run("nmcli", "-w", "25", "connection", "up", "uuid", uid, "ifname", dev)


def bound_interfaces() -> tuple[str, ...]:
    return tuple(
        sorted(
            node.name
            for node in NET.iterdir()
            if (node / "device/driver/module").resolve().name == "8852cu"
        )
    )


def owned_interfaces(s: dict[str, str], expected: tuple[str, ...]) -> None:
    """Validate every module-bound interface before changing any device."""
    management(s)
    require(set(bound_interfaces()) == set(expected), "Unexpected module-bound interface")
    require(set(expected) <= {AP, STA}, "Unexpected radio interface name")
    phys = set()
    for dev in expected:
        require(dev != s["management"], "Management interface protected")
        node = NET / dev
        require(
            str((node / "device").resolve(strict=True)) == s["usb"],
            "Unexpected USB identity",
        )
        phys.add((node / "phy80211").resolve(strict=True))
        require(
            active(dev) in ("", "--", s["original_ap"], s["ap"], s["sta"]),
            "Unexpected active profile",
        )
    require(len(phys) <= 1, "Unexpected radio identity")


def controlled_down(s: dict[str, str], expected: tuple[str, ...]) -> None:
    """Prevent reactivation and verify kernel administrative flags."""
    owned_interfaces(s, expected)
    for dev in expected:
        run("nmcli", "device", "set", dev, "autoconnect", "no")
    owned_interfaces(s, expected)
    for dev in expected:
        owner = active(dev)
        if owner not in ("", "--"):
            run("nmcli", "con", "down", "uuid", owner)
        run("nmcli", "device", "set", dev, "managed", "no")
    for dev in expected:
        for _ in range(15):
            if active(dev) in ("", "--") and field(dev, "GENERAL.STATE").split()[:1] == ["10"]:
                break
            time.sleep(1)
        else:
            raise RuntimeError("Device did not become unmanaged")
        run("ip", "link", "set", "dev", dev, "down")
    owned_interfaces(s, expected)
    for dev in expected:
        require(
            not int((NET / dev / "flags").read_text().strip(), 16) & 1,
            "Interface remains administratively UP",
        )


def restore(s: dict[str, str]) -> None:
    if "management" in s and Path(__file__).with_name("scc_lab.py").exists():
        with lab_helper().kernel_stage("baseline_restoration"):
            restore_baseline(s)
    else:
        restore_baseline(s)


def restore_baseline(s: dict[str, str]) -> None:
    print("Restoring original radio and AP", flush=True)
    if "management" in s and not roles(1) and LOADED.exists():
        controlled_down(s, bound_interfaces())
    if "management" in s and roles(1) and (NET / AP).exists():
        owned_interfaces(s, (AP,))
    if s.get("stage") == "control" and roles(1) and active(AP) == s["sta"]:
        controlled_down(s, (AP,))
    # Removing the trial device also removes its device-scoped default route.
    for role in ("ap", "sta"):
        uid = s[role]
        name = run("nmcli", "-g", "connection.id", "connection", "show", "uuid", uid, optional=True)
        if name == "impact-lab-" + uid:
            run("nmcli", "connection", "delete", "uuid", uid, optional=True)
    if not roles(1):
        if LOADED.exists():
            if "management" in s:
                bound = bound_interfaces()
                owned_interfaces(s, bound)
                for dev in bound:
                    require(
                        not int((NET / dev / "flags").read_text(), 16) & 1,
                        "Interface remains administratively UP",
                    )
            run("modprobe", "-r", "8852cu")
        run("modprobe", "8852cu")
    configured = False
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        time.sleep(2)
        if not roles(1) or not (NET / AP).exists():
            continue
        if "management" in s:
            owned_interfaces(s, (AP,))
        try:
            require(
                str((NET / AP / "device").resolve(strict=True)) == s["usb"], "AP hardware changed"
            )
            if "management" in s and not configured:
                run("nmcli", "device", "set", AP, "autoconnect", "no")
                run("nmcli", "device", "set", AP, "managed", "yes")
                configured = True
            owner = active(AP)
            if owner != s["original_ap"]:
                if owner not in ("", "--"):
                    continue
                if "management" in s and not field(AP, "GENERAL.STATE").startswith("30"):
                    continue
                up(s["original_ap"], AP)
            if active(AP) == s["original_ap"] and field(AP, "IP4.ADDRESS") == s["address"]:
                if "management" in s and not field(AP, "GENERAL.STATE").startswith("100"):
                    continue
                require(
                    not {s["sta"], s["ap"]}.intersection(
                        run("nmcli", "-g", "UUID", "con", "show").splitlines()
                    ),
                    "Trial profiles remain",
                )
                if "management" in s:
                    management(s)
                    require(not (NET / STA).exists(), "Secondary interface remains")
                    require(route(PROBE).get("dev") == s["management"], "Default route changed")
                    if "test_ip" in s:
                        require(
                            route(s["test_ip"]).get("dev") == s["management"],
                            "Trial host route remains",
                        )
                if "management" in s:
                    run("nmcli", "device", "set", AP, "autoconnect", s.get("ap_autoconnect", "yes"))
                STATE.unlink()
                run("systemctl", "stop", s["unit"] + ".timer", optional=True)
                print("Original AP UUID and address restored")
                return
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            continue
    raise RuntimeError("Restoration incomplete. Inspect the AP from the recovery console.")


@cache
def lab_helper() -> Any:
    # The isolated interpreter omits the script directory. Load only this sibling.
    import importlib.util

    spec = importlib.util.spec_from_file_location("scc_lab", Path(__file__).with_name("scc_lab.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("Missing wired trial helper")
    module: Any = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.lab = sys.modules[__name__]
    return module


def check(s: dict[str, str]) -> None:
    management(s)
    if "management" in s:
        lab_helper().status(s)
        return
    lab_helper().wireless_status(s)


def start(s: dict[str, str], options: list[str]) -> None:
    if "management" in s:
        s["ap_autoconnect"] = ap_autoconnect()
        require(s["ap_autoconnect"] in ("yes", "no"), "Unknown AP autoconnect setting")
    script = RUN / "restore.py"
    script.write_bytes(Path(__file__).read_bytes())
    (RUN / "scc_lab.py").write_bytes(Path(__file__).with_name("scc_lab.py").read_bytes())
    timer = s["unit"]
    STATE.write_text(json.dumps(s))
    try:
        run(
            "systemd-run",
            "--unit=" + timer,
            "--on-active=15min",
            "--timer-property=AccuracySec=1s",
            "--property=TimeoutStartSec=240",
            "/usr/bin/python3",
            "-I",
            str(script),
            "rollback",
            timer,
        )
        require(
            run("systemctl", "is-active", timer + ".timer") == "active", "Rollback timer inactive"
        )
    except Exception:
        STATE.unlink()
        raise
    print("15-minute recovery timer armed:", timer, flush=True)
    try:
        management(s)
        require(active(AP) == s["original_ap"], "Original AP changed")
        print(
            "Preparing standard driver control"
            if s.get("stage") == "control"
            else "Switching the AP driver",
            flush=True,
        )
        if "management" in s:
            lab_helper().validate(s)
        if "management" in s:
            with lab_helper().kernel_stage("baseline_shutdown"):
                controlled_down(s, (AP,))
            if s.get("stage") == "control":
                run("nmcli", "device", "set", AP, "managed", "yes")
                lab_helper().execute(s)
                return
            with lab_helper().kernel_stage("baseline_removal"):
                run("modprobe", "-r", "8852cu")
            with lab_helper().kernel_stage("trial_insertion"):
                run("insmod", str(ART / MODULE), *options)
            lab_helper().execute(s)
            return
        run("nmcli", "con", "down", "uuid", s["original_ap"])
        run("modprobe", "-r", "8852cu")
        run("insmod", str(ART / MODULE), *options)
        for _ in range(30):
            time.sleep(1)
            if (
                roles(2)
                and (NET / STA).exists()
                and run(
                    "nmcli", "-g", "GENERAL.STATE", "dev", "show", STA, optional=True
                ).startswith("30")
            ):
                break
        require(
            roles(2)
            and (NET / AP / "phy80211").resolve(strict=True)
            == (NET / STA / "phy80211").resolve(strict=True)
            and str((NET / AP / "device").resolve(strict=True)) == s["usb"],
            "Expected two interfaces on original AP radio",
        )
        if active(AP) == s["original_ap"]:
            run("nmcli", "con", "down", "uuid", s["original_ap"])
        for role, dev in (("sta", STA), ("ap", AP)):
            require(active(dev) in ("", "--"), "Unexpected active profile")
            require(
                run("systemctl", "is-active", timer + ".timer") == "active", "Rollback timer lost"
            )
            print("Starting trial", role, "on", dev, flush=True)
            temporary(s, role, True)
            up(s[role], dev)
            management(s)
        addr = IPv4Interface(field(STA, "IP4.ADDRESS"))
        require(
            str(addr.ip) != s["local"] and IPv4Address(s["gateway"]) in addr.network,
            "Unexpected trial lease",
        )
        run(
            "ip",
            "-4",
            "route",
            "add",
            "default",
            "via",
            s["gateway"],
            "dev",
            STA,
            "src",
            str(addr.ip),
            "metric",
            str(int(s["metric"]) - 1),
        )
        check(s)
    except BaseException:
        if STATE.exists():
            try:
                restore(s)
            except (RuntimeError, OSError, subprocess.SubprocessError) as recovery_error:
                print("Recovery incomplete:", type(recovery_error).__name__, file=sys.stderr)
        raise


def main() -> None:
    require(os.geteuid() == 0, "Requires root")
    os.umask(0o077)
    RUN.mkdir(mode=0o700, exist_ok=True)
    trusted(RUN)
    require(RUN.stat().st_mode & 0o077 == 0, "Private state directory required")
    with (RUN / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        action = sys.argv[1]
        if action in ("wired-preflight", "wired-trial"):
            require(not STATE.exists(), "An experiment is already recorded")
            args = lab_helper().parse(sys.argv[3:])
            options = [] if args["stage"] == "control" else verify_module()
            state = preflight(sys.argv[2], args)
            print("Ethernet baseline verified. Live tests interrupt the AP.", flush=True)
            if action == "wired-trial":
                start(state, options)
        elif action in ("preflight", "trial"):
            require(not STATE.exists(), "An experiment is already recorded")
            options = verify_module()
            state = preflight(sys.argv[2])
            print(
                "Baseline verified. Trial will interrupt the AP and use channel",
                state["channel"],
                flush=True,
            )
            if action == "trial":
                start(state, options)
        elif STATE.exists():
            s = json.loads(STATE.read_text())
            if action == "rollback":
                if len(sys.argv) == 2 or sys.argv[2] == s["unit"]:
                    restore(s)
            elif action == "status":
                print(run("systemctl", "list-timers", s["unit"] + ".timer"))
                check(s)
        else:
            print("No active trial")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.exit(str(error))
    except (
        ValueError,
        KeyError,
        IndexError,
        OSError,
        ImportError,
        TypeError,
        subprocess.SubprocessError,
    ) as error:
        sys.exit("Trial failed: " + type(error).__name__)
