#!/usr/bin/env python3
"""Apply the RK3328-specific DMA policy to the pinned kernel source."""

from pathlib import Path
import sys


def main() -> None:
    """Require a translated domain only for the RK3328 VEPU2 master."""
    path = Path(sys.argv[1]) / "drivers/iommu/rockchip-iommu.c"
    source = path.read_text()
    anchor = "static const struct iommu_ops rk_iommu_ops = {"
    if source.count(anchor) != 1:
        raise SystemExit("Unexpected Rockchip IOMMU source")
    callback = """static int rk_iommu_default_domain_type(struct device *dev)
{
	if (of_machine_is_compatible("rockchip,rk3328") &&
	    of_device_is_compatible(dev->of_node, "rockchip,vpu-encoder-v2"))
		return IOMMU_DOMAIN_DMA;

	return 0;
}

"""
    source = source.replace(
        anchor, callback + anchor + "\n\t.def_domain_type = rk_iommu_default_domain_type,"
    )
    path.write_text(source)


if __name__ == "__main__":
    main()
