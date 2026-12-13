# RTL8852CU hardware recipe

Observed on Libre Computer ROC-RK3328-CC, Debian 12, kernel
6.12.73-g6b2d05eda916, BrosTrend AXE5400 (0bda:c832).
Install matching headers and dependencies first: dkms, gcc-12, make, bc,
binutils, libelf-dev, libssl-dev, bison, flex, iw, usbutils, wireless-regdb.

Acquire the Arm GNU 14.2.rel1 aarch64 host/aarch64 Linux target archive
and BrosTrend rtl8852cu-dkms 1.19.22-103b4 Debian package from their official
distribution sites. Obtain independently trusted SHA-256 digests before
installation. The vendor URL is mutable; do not substitute a newer package.
No trusted artifact digests have yet been recorded in this repository.

```bash
bash deploy/drivers/realtek/rtl8852cu/install.sh --plan
sudo bash deploy/drivers/realtek/rtl8852cu/install.sh \
    "$GCC_ARCHIVE" "$GCC_SHA256" "$DRIVER_DEB" "$DRIVER_SHA256" US
sudo bash deploy/renegade/validate.sh
```

If vendor modprobe options conflict, review and comment out the vendor
options line (not the blacklist) before rerunning. Do not remove unrelated
options blindly. The recipe does not overwrite differing managed settings.
The upstream signed regulatory database is required on the observed kernel;
restore Debian's automatic selection with update-alternatives --auto
regulatory.db if reverting. Never disable signature verification.

The original modpost is preserved beside the repaired executable. Restore it
only when reverting the header repair; the original is incompatible with
Bookworm glibc. A header package upgrade may replace the repaired executable.
The compiled module backup is not a substitute for DKMS registration.

For removal, stop the managed hotspot first, remove the NetworkForge options
and kernel-specific DKMS override after review, and remove the vendor package
using the package manager. Do not unload shared cfg80211 while Wi-Fi is in use.

USB 3.0, initial idle stability and US regulatory acceptance were observed.
DKMS lifecycle, cold boot, sustained AP traffic and this automated recipe
remain unverified. Start with 5 GHz channel 36; do not use no-IR channels.

## Single-channel AP and client experiment

The installed DKMS 1.19.22 driver on Foundation R1 reported one interface.
The source includes concurrent-mode and interface-combination code. This
does not prove that firmware, NetworkManager or the driver can maintain both
roles. The Impact production broker continues to reject shared radios.

From the repository root on the Renegade, use Bash to capture the baseline
and build a separate experiment. Check the source package provenance before
compiling. Use the existing trusted DKMS source and prepared kernel headers.
The build requires the native compiler described above and gcc-12 for host
utilities. Set CC and HOSTCC explicitly for other compatible installed paths.

```bash
driver=deploy/drivers/realtek/rtl8852cu
bash "$driver/scc.sh" plan
(
    set -o pipefail
    log=$(mktemp "${TMPDIR:-/tmp}/impact-scc-log.XXXXXXXX") || exit 1
    (sudo bash "$driver/scc.sh" inspect && bash "$driver/scc.sh" build) 2>&1 | tee "$log"
    status=${PIPESTATUS[0]}
    forge-clipboard < "$log" || true
    echo "Diagnostics saved in $log"
    exit "$status"
)
```

Only inspection uses root for kernel log and proc access. Build runs as the
regular user in a fresh private directory. It passes CONFIG_CONCURRENT_MODE=y
and CONFIG_MCC_MODE=n to make. A guard in the copied cfg80211 translation
unit rejects a missing concurrency macro, any interface count other than two,
MCC or DBCC. The compiled module must include a networkforge_trial=scc2 tag.
An ARM64 ELF, release, USB alias and applicable symbol CRC check must pass.
The result directory contains 8852cu-scc-trial.ko, a manifest, log and checksums.
Use only a successful run. Never package this trial as a normal release.

### Separate startup issue

Distinguish the initial disk-to-Wi-Fi transition and high-speed to SuperSpeed
switch from later repeated SuperSpeed resets. The warning at phl_role.c:1975
means role shutdown failed during cleanup. Capture the first complete stack,
especially the workqueue and caller of usb_reset_device. Compare reset counts
and timestamps on repeated cold boots using a known-good supply and direct USB
connection. Record whether resets continue after initialization. Leave the
USB mode and power settings unchanged while establishing this baseline.

### Hardware acceptance and recovery

Building requires no rollback. No module is installed, loaded or registered.
Keep the installed DKMS module, boot entries and dual-radio profiles intact.
Before any separate live test, resolve recurring reset warnings, arrange a
serial console and independent recovery, and use an isolated lab image.
Loading an experimental module interrupts AP service. Do not attempt it over
the management Wi-Fi. Respect module signature enforcement.

On the lab image use a temporary module load only, with no persistent driver
or autoconnect changes. Confirm the loaded build via drv_cfg, inspect iw dev
and iw phy, and verify two interfaces on one physical radio. Use a controlled
upstream on a legal fixed channel and place the lab AP on that same channel.
Verify both roles simultaneously, client DHCP, local DNS and continuous HTTPS
access from a second device. Measure iperf3 in both directions and repeat
during upstream scans, bad credentials, disconnects and upstream recovery.
Check cross-channel selection fails safely without moving the management AP.
Reject any AP interruption, loss of local access, reset loop or kernel warning.
Reboot the unmodified baseline image for recovery, check CONFIG_IFACE_NUMBER
has returned to one and recheck both dedicated radios and the local portal.

### Temporary dual-role test on the verified R1 lab setup

Use an isolated test appliance with an independent console. This interrupts
the original AP, briefly changes the host IPv4 default route and allows
NetworkManager shared-mode clients to use the upstream. It cannot guarantee
traffic isolation or VPN protection. Do not use on a protected deployment.
The lab helper requires wlan0 as the independent SSH management station,
wlan1 as the original shared AP and wlan2 available for the trial station.
It assumes both radios can join the same home network. Use a second phone
or laptop for AP tests. No interface names or role exceptions are added to
the production library.

Use a trusted build previously validated on this hardware. Place its four
result files in /var/lib/networkforge/driver-trials/8852cu-scc as root,
with a private directory and root-only files. Checksums detect corruption
but do not authenticate a build. The helper needs Debian python3-dbus,
NetworkManager system-owned WPA-PSK profiles, systemd, iw and iproute2.
From the repository root on the independent SSH session run

```bash
driver=deploy/drivers/realtek/rtl8852cu/scc.sh
sudo bash "$driver" preflight "$SSH_CONNECTION"
sudo bash "$driver" trial "$SSH_CONNECTION"
sudo bash "$driver" status
```

Preflight reads profiles over the system bus and validates the return route,
module and baseline without changing networking. Trial repeats those checks
and arms a 15-minute timer before switching drivers. The timer runs a private
copy in /run/impact-scc independent of the checkout and SSH session. The
in-memory profiles reuse the AP address, name and credentials and select
the management station's current BSSID and channel. The trial station has
a higher subnet metric and no DHCP default or DNS. A device-scoped default
via the same gateway gets a metric one lower than the management default.
Existing policy rules, VPN connections and an active Impact broker block
this test. Route checks predict the selected path. Real traffic, ARP behavior
on overlapping interfaces and connectivity require separate confirmation.

Run status before and after a client IPv4 download and check wlan2 counters.
Check local DHCP, DNS, HTTP and the actual AP channel. A dropped trial
station may return traffic to wlan0, invalidating throughput results.
The direct home subnet stays on wlan0, so use an off-subnet destination.
Avoid scanning or changing upstream channels in this first test.

For immediate recovery run

```bash
sudo bash "$driver" rollback
sudo grep CONFIG_IFACE_NUMBER /proc/net/rtl8852cu/drv_cfg
nmcli device status
ip -4 route
```

If the checkout is unavailable use `sudo /usr/bin/python3 -I /run/impact-scc/restore.py rollback`.
Rollback deletes only matching generated UUIDs and names, unloads the
temporary module, restores the installed module and retries AP activation
while devices initialize. The temporary route disappears with the device.
Check the original AP from a client. Use the printed systemd unit name with
journalctl for timer logs. A kernel hang or failed unload requires console
recovery and potentially rebooting the original image. Record any warning
or AP outage. Leave production shared-radio rejection enabled.
