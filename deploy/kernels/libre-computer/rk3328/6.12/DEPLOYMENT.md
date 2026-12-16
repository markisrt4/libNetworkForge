# Experimental kernel deployment contract

The hosted build must preserve the original Libre Computer boot entry. Never install or reboot automatically.

The archive contains the kernel, board DTB, configuration, encoder module, complete staged module tree and module checksums. Verify both SHA256SUMS and modules.SHA256SUMS after extraction. The module directory must match kernel.release exactly. Do not mix modules from the running kernel with the experimental kernel.

Before deployment, compare the final configuration against the running known-good kernel, including DRM/HDMI, Ethernet, RTL8XXXU, MMC/Btrfs, USB, serial, nftables and WireGuard. A configuration match is not proof of hardware initialization.

Matching ARM64 kernel headers and Debian packages are still required for DKMS and supported installation. Host-built header helper binaries must not be shipped as ARM64 executables. Test package installation and removal before publishing. Use a local console and preserve the original kernel as the default.

The compilation cache is an optimization, not an artifact trust mechanism. Exact artifact reuse requires a fingerprint covering source, patch, config, build scripts, toolchain identity and packaging policy, plus verification of the reused artifact. Until implemented, rebuild using ccache.

## Deployment tools

Use `stage-kernel.sh` on the ARM64 target to prepare the layout consumed by
`install-kernel.sh`. The latter supports only the explicitly checked EFI/GRUB
layout and attempts to restore the original configuration and remove newly
created files if installation fails. It never reboots. The separate
`stage-deployment.sh` produces a portable versioned file tree, not an input to
the GRUB installer. Keep recovery media available; power loss is not covered
by shell rollback. The raw hosted archive can be published even if Debian
packaging fails, but neither artifact is hardware-certified.
