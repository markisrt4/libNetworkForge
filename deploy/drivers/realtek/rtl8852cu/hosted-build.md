# Renegade RTL8852CU

This build targets Renegade ARM64 foundation kernels
`6.12.73-forge-foundation-r1` and `6.12.73-forge-foundation-r2`. On target,
install only for the exact running release. Keep the stock and R1 boot
entries and current networking available for recovery.

```mermaid
flowchart LR
    Run[Foundation workflow run] --> Headers[Verified matching headers]
    Vendor[Digest-pinned vendor package] --> Source[Extracted source]
    Headers --> Build[Native ARM64 Kbuild]
    Source --> Build
    Build --> Check[Module and USB alias validation]
    Check --> Package[Kernel-specific Debian package]
    Package --> Plan[Target installation plan]
```


<div class="forge-diagram-legend">

**Diagram legend**

- Rectangles show build inputs, validation steps, and deployment artifacts.
- Directed arrows show how verified inputs flow through packaging to installation planning.

</div>

## Acquire and build

Obtain `rtl8852cu-dkms` version `1.19.22-103b4` through a verified BrosTrend
distribution channel. The authoritative package URL, independent digest and
redistribution terms remain unresolved. Record the supply channel and verify
an independently authenticated SHA-256. Read the package copyright file and
source notices using extraction. Record the license and arrange corresponding
source and notices before permitting artifact publication. The build extracts
the package with `dpkg-deb -x` and does not run vendor maintainer scripts.

On a native ARM64 build host with GCC 14 and the matching foundation artifacts:

```sh
bash deploy/drivers/realtek/rtl8852cu/test-validation.sh
bash deploy/drivers/realtek/rtl8852cu/build.sh \
    "$foundation_artifacts" "$driver_deb" "$output" "$release" "$driver_sha256"
bash deploy/drivers/realtek/rtl8852cu/package.sh "$output"
```

After maintainer authorization, use an approved foundation run and verified
vendor provenance to dispatch the hosted native build:

```sh
gh workflow run renegade-rtl8852cu.yml --repo markisrt4/libNetworkForge \
    --ref feature/hardware-deployment \
    -f foundation_run="$foundation_run" -f kernel_release="$release" \
    -f driver_url="$driver_url" -f driver_sha256="$driver_sha256" \
    -f build_environment=ubuntu -f publish_approved=false
```

The dispatch defaults to no artifact publication. A published package needs a
trusted digest conveyed independently of the download. Select `build_environment=bookworm` and provide
`bookworm_toolchain_sha256` for the native Bookworm path. It reuses the MPP
modpost repair and the pinned Arm compiler archive. The hosted paths still
need qualification. x86-64 host utility rebuild and separate structured
validation reports remain pending. The build records module metadata and SHA-256
digests in a JSON manifest and checks imported symbol CRCs when kernel
modversioning is enabled. A successful module link
does not establish that the running kernel will accept the module and its
dependencies.

## Plan, install and recover

```sh
bash deploy/drivers/realtek/rtl8852cu/plan-install.sh "$deb" "$module_deb_sha256"
dpkg-deb --info "$deb"
dpkg-deb --contents "$deb"
uname -r
dkms status
modprobe --dry-run --verbose 8852cu
```

The package pre-install hook repeats the running kernel and conflict checks.
An existing DKMS registration, loaded module or duplicate file blocks
installation. Leave an active or in-progress vendor DKMS installation alone.
Review package control scripts and kernel signing policy. After operator
approval, run the emitted installation command. The package regenerates
module dependencies. Resolve signing errors with a key trusted by the target
kernel. Activate separately with `sudo modprobe 8852cu`. Never force-load.

On an installation failure, record `dpkg --audit` and the installation output.
Review package ownership before using the emitted purge command to remove the
new package. If the module has already been loaded or bound to an interface,
plan rollback in a maintenance window with console recovery. Package purge
does not unload an active module. The guarded installer stages a private copy, serializes Forge installs and
checks module resolution before reporting success. A failed first install
attempts to purge only the package version it staged. Existing drivers
require a separate, reviewed migration.

## Physical acceptance

Run inventory checks before changing radio configuration:

```sh
lsusb -d 0bda:c832
lsusb -t
modinfo 8852cu
iw dev
iw list
iw reg get
nmcli -f DEVICE,TYPE,STATE,CONNECTION device status
```

Identify the LAN radio by its permanent MAC or persistent USB path, correlated
with `udevadm info --query=property --path="/sys/class/net/$lan"`. Select a
channel allowed for AP operation by both the hardware and the local regulatory
domain. Exclude disabled and no-IR channels. Only migrate the saved
`impact-vpn-ap` profile in an authorized maintenance window. Preserve its
SSID, credentials and gateway. Save a protected profile backup first.

From an independent client verify beacon visibility and association, then
obtain a DHCP lease and verify the address and gateway. NetworkManager
activation alone does not establish that a phone can see the SSID. From the
associated client:

```sh
ip address
ip route
dig @192.168.50.1 impact.home.arpa
curl --fail http://impact.home.arpa/
```

From WAN, verify TCP management ports are unreachable. From LAN, verify
internet forwarding using a controlled external address and verify the
expected VPN egress and fresh handshake using `sudo wg show` on the appliance.
In a controlled VPN outage test, confirm LAN management survives and client
IPv4, IPv6 and DNS egress stop. Use a controlled `iperf3` peer to measure
sustained throughput. Repeat association, DNS and protection checks after a
separately authorized reboot. Restore the saved profile and verify the previous
driver and stock boot entry during an authorized rollback test.
