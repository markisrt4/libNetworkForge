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

### Ethernet-managed qualification on the Renegade

Use this path for a direct IPv4 SSH session over eth0. Leave the Edimax
adapter disconnected from Wi-Fi. It can remain plugged in so interface
numbering stays stable. The installed Realtek AP must start as wlan1 and
wlan2 must be unused. The experiment checks the USB path and shared PHY
after loading the test module. Primary and secondary below refer to Linux
names wlan1 and wlan2. They do not prove the vendor's internal role indices.

**Every live stage interrupts the management AP.** Use a dedicated lab
image, a trusted checkout and module, local console recovery, and disposable
test credentials. Disconnect other clients. Keep production management and
VPN services off the lab image. Shared-mode NAT can forward traffic over
Ethernet. This is an unprotected lab test. Do not test protected workloads.
Keep the installed module and boot configuration intact. Check the baseline
for USB resets and driver warnings first. Do not continue after recurring
warnings, failed restoration or an unexpected role or route.

#### Read-only preflight

From the repository root in the Ethernet SSH session, run

```bash
driver=deploy/drivers/realtek/rtl8852cu/scc.sh
ip -4 route get "${SSH_CONNECTION%% *}"
sudo bash "$driver" inspect
sudo bash "$driver" wired-preflight "$SSH_CONNECTION" scan primary
```

Preflight uses a private lock directory under /run. It makes no network
changes. It checks the saved artifacts, baseline module, AP profile and
system-owned key, active profiles, IPv4 rules, Ethernet carrier, sole default
route and directly connected SSH return path. The original AP and Ethernet
must be the only active profiles apart from loopback. Existing custom routing
rules are unsupported. The original Wi-Fi-managed commands remain available
in the next section.

#### Compare scans and associations

Run one stage at a time. The following Bash helper keeps a temporary log,
copies it only after commands finish and preserves the trial exit code.
It does not automatically run another experiment. If disconnected, use
the independent console and check the recovery timer before doing anything else.

```bash
scc_measure() (
    set -o pipefail
    log=$(mktemp "${TMPDIR:-/tmp}/scc-log.XXXXXXXX") || exit 1
    started=$(date +%s)
    sudo bash "$driver" wired-trial "$SSH_CONNECTION" "$@" 2>&1 | tee "$log"
    result=${PIPESTATUS[0]}
    sudo bash "$driver" report "$started" 2>&1 | tee -a "$log"
    if command -v forge-clipboard >/dev/null; then
        forge-clipboard < "$log" || true
    elif command -v termux-clipboard-set >/dev/null; then
        termux-clipboard-set < "$log" || true
    fi
    echo "Local log $log"
    exit "$result"
)
```

Start with `scc_measure scan primary`. Check that the original AP has
returned and inspect the journal summary. Repeat with `scc_measure scan secondary`
only after a clean restoration. The scan stage requests a rescan on one
interface, reports row count without Wi-Fi names, then restores automatically.
An empty list is a diagnostic result. It does not qualify scanning.

For station and dual tests select an **inactive** NetworkManager infrastructure
profile with autoconnect disabled, DHCP, visible unique test SSID and a
system-owned WPA2 Personal key. Use `sudo nmtui` to create a dedicated
lab profile if necessary. Disable automatic connection before saving, omit
device and BSSID restrictions and never put the password on the command line.
Use a fixed legal channel in 1–11 or 36/40/44/48. For dual tests use the same
router and IPv4 gateway as Ethernet. Keep the AP subnet separate.

```bash
nmcli -f NAME,UUID,TYPE,DEVICE connection show
read -r -p "Lab station profile UUID: " profile
sudo bash "$driver" wired-preflight "$SSH_CONNECTION" station primary "$profile"
```

Optionally repeat each scan with the UUID appended to report matching
channel numbers for the selected network. Use `scc_measure station primary "$profile"`
to test association and DHCP alone. The temporary station has no pinned
BSSID, channel or band. It ignores upstream DNS and automatic routes and
does not acquire a default route. Original profiles are never edited.
Verify station status and restore promptly using the commands below.
Repeat separately with `secondary`. An association timeout before AP
activation is a station test failure. It cannot establish AP concurrency.

#### Test simultaneous roles and forwarding

Only proceed with a station assignment that passed in isolation. Choose a
public IPv4 address on a dedicated HTTPS test server you control. During the
test a temporary /32 route affects all IPv4 traffic to that address on this
lab appliance. No other traffic should use that server. Avoid shared CDN
addresses. The helper rejects an existing host route.

```bash
read -r -p "Test server IPv4: " target
sudo bash "$driver" wired-preflight "$SSH_CONNECTION" dual primary "$profile" "$target"
```

Run `scc_measure dual primary "$profile" "$target"` to start a station on
wlan1 and an AP on wlan2. For the reverse assignment use `secondary` after
restoring the baseline. The AP follows the observed station channel. A
channel mismatch, unexpected owner, lost management path or missing timer
during activation stops the trial and requests restoration. The operator
must monitor after startup. Status checks are snapshots.

On a second device connected to the temporary AP, verify DHCP, local DNS,
portal reachability and a download using a trusted HTTPS endpoint. Set
`host` and `target` on that client to the test server name and IPv4.

```bash
curl -4 --noproxy '*' --max-time 10 -fsS http://impact.vpn/ -o /dev/null
curl -4 --noproxy '*' --max-time 20 --resolve "$host:443:$target" \
    -fsS "https://$host/" -o /dev/null
```

Run status from SSH immediately before and after the download. Verify both
route lookups use the selected station and that its counters increase.
For stronger evidence confirm the transfer at the upstream wireless AP.
Other destinations still use eth0. If the station drops, the test route
may disappear and Ethernet can mask failure. Discard that result. Neither
routing evidence nor a transfer alone proves VPN protection.

#### Restore and investigate warnings

```bash
sudo bash "$driver" status
sudo bash "$driver" rollback
sudo bash "$driver" inspect
nmcli -f DEVICE,TYPE,STATE device status
ip -4 route show default
```

A successful station or dual stage stays active until manual rollback or
the independent 15-minute systemd timer. The private recovery script works
without the checkout using `sudo /usr/bin/python3 -I /run/impact-scc/restore.py rollback`.
Verify the original AP from a client. If the kernel hangs, use console
recovery and reboot the baseline image. A timer cannot repair a kernel hang.

For a summary covering restoration, record `since=$(date +%s)` before the
trial and run `sudo bash "$driver" report "$since"` after rollback.
The report counts current-boot journal entries, including resets across
all USB devices. Zero kernel lines means no evidence. The vendor code at
phl_role.c line 1975 warns when phl_wifi_role_stop fails. The baseline
and experimental builds both exhibited it during teardown. Directory
names in the warning identify the likely build. The helper waits for
NetworkManager deactivation before module removal and readiness before
AP restoration. That does not establish the cause of the firmware or
role-stop failure. Retain the first full trace locally for driver review.
Do not qualify a run with warnings, unstable USB, failed recovery or
management loss. Leave production shared-radio rejection enabled.

### Legacy Wi-Fi-managed dual-role test on the R1 lab setup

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


### Wired trial recovery and stage diagnostics

Keep the Ethernet management session connected throughout qualification.
The recovery timer is armed before changing the radio. Recovery checks the
module-bound interface set, USB identity, active profiles and administrative
link flags before unloading a partially initialized module. Zero, one or two
owned interfaces may be present. Unexpected ownership stops recovery and
retains the recovery state for console inspection.

The original AP device autoconnect setting is captured before shutdown and
restored after verifying the original profile, address and management routes.
A successful simulated recovery is not proof of hardware recovery.

Wired trials emit sanitized JSON kernel counters for baseline_shutdown,
baseline_removal, trial_insertion, station_association, ap_activation and
baseline_restoration. Each interval uses the current boot journal and wall-clock
bounds; delayed messages or clock changes can affect attribution. An
available=false event indicates collection failure, not absence of errors.
Raw kernel messages are not included in these events. The aggregate report
remains available. Recovery can operate without the diagnostic helper.

Run the targeted SCC tests and full Forge CI validation before hardware
qualification. Do not rebuild or deploy the driver solely to validate these
software changes.


### Station discovery and standard-driver control

Before association, the helper requests a scan and waits for NetworkManager's
LastScan timestamp to advance. It reads cached rows only after that completion
signal. Station discovery allows three attempts, each with a 25-second polling
window and a three-second retry delay. A completed scan is not proof that
every cached access point is current. A missing target stops association.

First compare the installed single-interface driver with the experimental
driver using the same inactive station profile and fixed legal upstream
channel. From the Ethernet SSH session, with independent console recovery:

```bash
sudo bash "$driver" wired-preflight "$SSH_CONNECTION" control primary "$profile"
scc_measure control primary "$profile"
```

Control interrupts the AP but does not replace the installed module or
require the experimental artifact. On success it remains active until
manual rollback or the recovery timer. Run status, rollback and baseline
inspection before any further trial. Then compare station primary and
station secondary separately. Do not proceed to dual testing until an
experimental station assignment passes.

The regulatory event reports counts of DFS and NO-IR rules, not a complete
per-channel regulatory assessment. Dual trials conservatively restrict
discovery and the actual associated channel to 1–11 or 36/40/44/48.
Local regulatory requirements still apply.

Failed association emits selected NetworkManager state transitions and
reason tokens from the current boot journal, bounded by the activation
interval. The transient GENERAL.REASON value can already have reset to
zero. Journal availability and timing limit diagnostic completeness.
No raw journal lines or network names are emitted by these events.
