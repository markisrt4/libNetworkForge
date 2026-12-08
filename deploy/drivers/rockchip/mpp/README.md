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
