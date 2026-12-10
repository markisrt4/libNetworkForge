# Installer validation notes

The experimental installer supports ARM64, mounted EFI, a root filesystem
with a UUID and FSROOT=/, an empty GRUB environment, and a fixed\nGRUB_DEFAULT of either 0 or an existing NetworkForge entry ID. The installer\nverifies that a configured named default is present before and after GRUB\nregeneration, and never selects the experimental entry automatically.
Vendor timeout and menu settings are preserved. Both foundation and combined
VEPU2 releases are supported. No Debian package maintainer scripts are invoked.

## Stage and install

From this recipe directory, run as an ordinary user:

```bash
bash stage-kernel.sh /path/to/verified/linux-image-RELEASE_VERSION_arm64.deb /path/to/new-stage
sudo bash install-kernel.sh install /path/to/new-stage
```

The Debian package must be listed in the adjacent SHA256SUMS manifest.
Alternatively pass the extracted raw artifact directory as the first staging
argument. Staging normalizes gzip-compressed images to raw ARM64 Image format,
checks the image magic and records checksums for the complete runtime module
tree and boot files. Trust the artifact source and protect the stage from
concurrent modification before root installation. Re-stage older layouts.

The installer places config and System.map in /boot before generating the
initramfs, creates an isolated EFI boot entry, and checks the complete first
GRUB menu entry before and after publication. It refuses existing release
paths and does not reboot.

## Remove and recover

Boot the stock kernel first, then run:

```bash
sudo bash install-kernel.sh remove RELEASE
```

Removal requires the ownership marker and refuses the running release.
New installations record checksums of owned boot metadata; modified metadata
must be reviewed manually before removal. Older installations without this
record do not have their /boot metadata removed automatically.

Installation attempts roll back created files on ordinary command failures.
The installer is not power-loss transactional. Preserve a bootable backup and
working local or serial console before selecting the experimental entry.
GRUB syntax checks do not certify bootability. This path does not install DKMS
headers. Foundation boot and external driver hardware validation remain
mandatory before deployment acceptance.
