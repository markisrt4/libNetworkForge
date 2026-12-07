# Installer validation notes

The experimental installer supports only ARM64, mounted EFI, a root filesystem with a UUID and FSROOT=/, and GRUB_DEFAULT=0 without drop-in configuration. It stages a separate EFI boot entry and does not invoke Debian package maintainer scripts. It generates an initramfs on the target. It refuses existing release paths and refuses removal of the running release.

Run only after reviewing the verified artifact and staging it with stage-kernel.sh. Installation and removal require root. If installation fails after creating the ownership marker, inspect the partial installation before using remove. The installer is not transactional; power loss and GRUB update failures require manual recovery. Preserve a bootable backup and serial console. This path does not install DKMS headers. Hardware validation remains mandatory.
