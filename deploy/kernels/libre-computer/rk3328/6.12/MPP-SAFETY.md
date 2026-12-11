# Experimental MPP safety and release gates

The RK3328 VEPU2 MPP module is **experimental**. It does not register
drivers by default. After a baseline boot and only with serial logging
available, load it explicitly with `sudo modprobe rk_vcodec enable=1`.
Do not blacklist the original kernel module for this test. This gate does
not disable device-tree IOMMU probing.

## Offline artifact checks

The kernel build invokes `validate-artifacts.py OUTPUT` after generating
the raw artifact checksum manifest. With `BUILD_DEB=1`, it also invokes
`validate-artifacts.py OUTPUT --require-debs`. The validator checks
checksums and required raw outputs, and uses `dpkg-deb` to inspect the
arm64 image and headers packages without installing them.

Run the hardware-independent regression suite with:

```bash
python -m unittest discover -s deploy/kernels/libre-computer/rk3328/6.12 -p 'test_*.py'
```

Do not deploy any build that fails validation. Preserve the last bootable
kernel, initramfs, device tree and modules before replacing files. Keep
serial access and a known-good GRUB entry available for recovery.

## Unresolved driver risks

These protections do **not** certify the vendor driver. Before enabling
MPP on hardware, review and test runtime PM acquisition/release balance,
reset controller return codes and recovery paths, DMA mapping and buffer
lifetimes, IOMMU attachment, and complete service probe/remove unwind.
A successful cross-build alone does not prove these runtime properties.
Physical acceptance remains blocked until serial access is available.
