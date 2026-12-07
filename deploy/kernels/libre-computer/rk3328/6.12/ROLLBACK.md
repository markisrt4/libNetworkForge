# Safe deployment and rollback

Run verify-artifact.sh against the extracted, checksum-verified archive. Run stage-kernel.sh as an ordinary user with that directory and a new staging directory. This is a nonprivileged preparation step, not installation.

Before privileged installation, verify the target's current kernel, root UUID, EFI mount, GRUB default and available space. Confirm the experimental release is distinct and that its module directory does not already exist. Keep the original kernel, initramfs, DTB and module tree untouched. Do not install Debian packages until their maintainer scripts and ARM64 header helper compatibility have been checked.

The intended installation is a separate experimental boot entry, with a matching initramfs and complete module tree. Do not change the default boot selection or reboot automatically. A serial console is strongly recommended. If the experimental kernel fails, power cycle and select the original entry. After booting the original kernel, remove only the experimental entry and files recorded by the installer. Never remove the running kernel.

Privileged installation, initramfs generation, GRUB integration and automated removal are not implemented by the staging script.
