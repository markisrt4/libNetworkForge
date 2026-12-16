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
