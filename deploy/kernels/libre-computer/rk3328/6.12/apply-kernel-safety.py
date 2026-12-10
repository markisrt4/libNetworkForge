#!/usr/bin/env python3
"""Apply narrowly scoped native IOMMU safety corrections to pinned Linux."""

import sys
from pathlib import Path


def replace_once(source: str, old: str, new: str) -> str:
    """Reject unexpected source revisions rather than silently skipping edits."""
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one source anchor: {old!r}")
    return source.replace(old, new, 1)


def main() -> None:
    """Prevent native IOMMU MMIO after a failed clock enable."""
    path = Path(sys.argv[1]) / "drivers/iommu/rockchip-iommu.c"
    source = path.read_text()
    source = replace_once(
        source,
        "\t/* Ignore error while disabling, just keep going */\n"
        "\tWARN_ON(clk_bulk_enable(iommu->num_clocks, iommu->clocks));",
        "\t/* Never access registers when the clocks could not be enabled. */\n"
        "\tif (WARN_ON(clk_bulk_enable(iommu->num_clocks, iommu->clocks)))\n"
        "\t\treturn;",
    )
    source = replace_once(
        source,
        "\tret = rk_iommu_enable_paging(iommu);\n\nout_disable_stall:\n"
        "\trk_iommu_disable_stall(iommu);",
        "\tret = rk_iommu_enable_paging(iommu);\n\nout_disable_stall:\n"
        "\tif (rk_iommu_disable_stall(iommu) && !ret)\n"
        "\t\tret = -ETIMEDOUT;",
    )
    path.write_text(source)


if __name__ == "__main__":
    main()
