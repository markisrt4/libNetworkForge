# Experimental external VEPU2 module

The stock Libre Computer 6.12.73 kernel supports external modules but lacks
four required Rockchip recovery exports. Use the matching foundation kernel
and headers; do not bypass MODPOST or substitute no-op recovery functions.

From the repository root, with a separate clean checkout of the pinned
Libre Computer source:

```sh
bash deploy/drivers/rockchip/mpp/prepare.sh "$CLEAN_KERNEL_SOURCE" "$NEW_MPP_OUTPUT"
bash deploy/drivers/common/build-module.sh "/lib/modules/$(uname -r)/build" "$NEW_MPP_OUTPUT"
```

The builder defaults to the native ARM GNU 14.2 toolchain under /opt/toolchains.
Override CROSS_COMPILE and HOSTCC for other build hosts. The preparation
script checks the captured bundle and applies the checked safety corrections.

The source workflow validates extraction independently of kernel compilation.
A successful source workflow is not evidence of a successful module build.
The four required exports must be present in the matching Module.symvers.

Do not install or load the resulting driver until DMA ownership, reset
recovery and shutdown are validated. Keep the original bootable kernel and
serial recovery available. The existing combined kernel remains a fallback.

## Debian Bookworm compatibility

The original foundation header package contains a modpost executable requiring
glibc 2.38. Bookworm uses glibc 2.36. Repair an extracted writable header tree
without changing the running kernel or installing packages:

```sh
HOSTCC=/usr/bin/gcc bash deploy/drivers/common/repair-header-tools.sh "$HEADERS"
HOSTCC=/usr/bin/gcc bash deploy/drivers/common/build-module.sh "$HEADERS" "$NEW_MPP_OUTPUT"
```

Keep GCC 14 for kernel code and use native GCC for host utilities. The repair
preserves generated ELF and device-table offsets and the original executable.
It does not modify Module.symvers or the kernel release.

To produce a separate repaired Debian artifact on ARM64 Bookworm:

```sh
bash deploy/drivers/common/repackage-headers.sh "$ORIGINAL_DEB" "$NEW_DEB"
```

The output retains the package version and kernel ABI; do not mix it with the
original artifact checksum manifest. The script emits a separate SHA-256 file.
The External MPP validation workflow accepts the original foundation run ID,
repairs the package in a native ARM64 Bookworm container, and compiles MPP
against the repackaged headers before publishing them. This is build
certification only, not runtime or boot acceptance. Other incompatible host
utilities cause certification to fail rather than being silently replaced.
