"""Renegade lab only. Run a temporary shared-channel trial with timed restoration."""

import fcntl
import importlib
import json
import os
import re
import subprocess
import sys
import time
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
from typing import Any
from uuid import uuid4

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


def active(dev: str) -> str:
    return field(dev, "GENERAL.CON-UUID")


def route(peer: str, *extra: str) -> dict[str, Any]:
    result = json.loads(run("ip", "-j", "-4", "route", "get", peer, *extra))
    require(len(result) == 1, "Ambiguous route")
    return dict(result[0])


def management(s: dict[str, str]) -> None:
    path = route(s["peer"])
    require(
        path.get("dev") == MGMT
        and path.get("prefsrc") == s["local"]
        and not path.get("gateway")
        and active(MGMT) == s["original_sta"],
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
            "interface-name": AP if ap else STA,
            "autoconnect": db.Boolean(False),
        }
    )
    wifi["band"] = s["band"]
    wifi["channel"] = db.UInt32(int(s["channel"]))
    if ap:
        wifi.pop("channel-width", None)
    else:
        wifi.pop("mac-address", None)
        wifi.pop("cloned-mac-address", None)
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


def preflight(ssh: str) -> dict[str, str]:
    require(len(ssh.split()) == 4, "Pass the current SSH_CONNECTION from the management login")
    peer, _, local, _ = ssh.split()
    require(
        not run("systemctl", "list-timers", "impact-wifi-rollback.timer", "--no-legend").strip(),
        "Previous rollback timer active",
    )
    require(
        set(run("nmcli", "-g", "TYPE", "con", "show", "--active").splitlines())
        <= {"wifi", "802-11-wireless", "loopback"},
        "Unexpected active connection type. Use the dedicated lab configuration.",
    )
    require(roles(1) and not (NET / STA).exists(), "Expected original single-interface module")
    require(
        (NET / AP / "device/driver/module").resolve().name == "8852cu"
        and (NET / MGMT / "phy80211").resolve(strict=True)
        != (NET / AP / "phy80211").resolve(strict=True),
        "Radio mismatch",
    )
    rules = json.loads(run("ip", "-j", "-4", "rule"))
    require(
        [r["priority"] for r in rules] == [0, 32766, 32767]
        and [r["table"] for r in rules] == ["local", "main", "default"],
        "Policy routing present",
    )
    defaults = json.loads(run("ip", "-j", "-4", "route", "show", "default"))
    require(
        len(defaults) == 1 and defaults[0]["dev"] == MGMT and defaults[0].get("metric", 0) > 1,
        "Expected one management default route",
    )
    require(
        run("systemctl", "is-active", "impact-radio.service", optional=True) != "active",
        "Stop trial planning while the production radio broker is active",
    )
    link = run("iw", "dev", MGMT, "link")
    band, ch = channel(MGMT)
    s = {
        "peer": str(IPv4Address(peer)),
        "local": str(IPv4Address(local)),
        "original_ap": active(AP),
        "original_sta": active(MGMT),
        "channel": str(ch),
        "band": band,
        "bssid": link.split()[2],
        "gateway": str(IPv4Address(defaults[0]["gateway"])),
        "metric": str(int(defaults[0]["metric"])),
        "ap": str(uuid4()),
        "sta": str(uuid4()),
        "usb": str((NET / AP / "device").resolve(strict=True)),
        "address": field(AP, "IP4.ADDRESS"),
        "unit": "impact-scc-" + uuid4().hex[:10],
    }
    require(
        re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", s["bssid"]), "Invalid upstream BSSID"
    )
    IPv4Interface(s["address"])
    management(s)
    require(field(MGMT, "IP4.GATEWAY") == s["gateway"], "Unexpected management gateway")
    for role in ("ap", "sta"):
        temporary(s, role, False)
    return s


def up(uid: str, dev: str) -> None:
    run("nmcli", "-w", "25", "connection", "up", "uuid", uid, "ifname", dev)


def restore(s: dict[str, str]) -> None:
    print("Restoring original radio and AP", flush=True)
    # Removing the trial device also removes its device-scoped default route.
    for role in ("ap", "sta"):
        uid = s[role]
        name = run("nmcli", "-g", "connection.id", "connection", "show", "uuid", uid, optional=True)
        if name == "impact-lab-" + uid:
            run("nmcli", "connection", "delete", "uuid", uid, optional=True)
    if not roles(1):
        if Path("/sys/module/8852cu").exists():
            run("modprobe", "-r", "8852cu")
        run("modprobe", "8852cu")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        time.sleep(2)
        if not roles(1) or not (NET / AP).exists():
            continue
        try:
            if active(AP) != s["original_ap"]:
                up(s["original_ap"], AP)
            if active(AP) == s["original_ap"] and field(AP, "IP4.ADDRESS") == s["address"]:
                require(
                    not {s["sta"], s["ap"]}.intersection(
                        run("nmcli", "-g", "UUID", "con", "show").splitlines()
                    ),
                    "Trial profiles remain",
                )
                STATE.unlink()
                run("systemctl", "stop", s["unit"] + ".timer", optional=True)
                print("Original AP UUID and address restored")
                return
        except (RuntimeError, OSError):
            continue
    raise RuntimeError("Restoration incomplete. Inspect the AP from the recovery console.")


def check(s: dict[str, str]) -> None:
    management(s)
    require(
        active(STA) == s["sta"]
        and active(AP) == s["ap"]
        and field(AP, "IP4.ADDRESS") == s["address"],
        "Trial profile mismatch",
    )
    require(channel(AP) == channel(STA) == (s["band"], int(s["channel"])), "Channel mismatch")
    require(route(PROBE).get("dev") == STA, "Default path is not the trial client")
    lan = IPv4Interface(s["address"])
    client = lan.network.broadcast_address - 1
    require(
        route(PROBE, "from", str(client), "iif", AP).get("dev") == STA, "Forwarding lookup mismatch"
    )
    print(
        "SSH via",
        MGMT,
        "| AP and client channel",
        s["channel"],
        "| IPv4 default and forwarded lookup via",
        STA,
    )
    print(run("ip", "-s", "link", "show", "dev", STA))


def start(s: dict[str, str], options: list[str]) -> None:
    script = RUN / "restore.py"
    script.write_bytes(Path(__file__).read_bytes())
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
        run("systemctl", "is-active", timer + ".timer")
    except Exception:
        STATE.unlink()
        raise
    print("15-minute recovery timer armed:", timer, flush=True)
    try:
        management(s)
        require(active(AP) == s["original_ap"], "Original AP changed")
        print("Switching the AP driver", flush=True)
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
        restore(s)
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
        if action in ("preflight", "trial"):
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
        subprocess.SubprocessError,
    ) as error:
        sys.exit("Trial failed: " + type(error).__name__)
