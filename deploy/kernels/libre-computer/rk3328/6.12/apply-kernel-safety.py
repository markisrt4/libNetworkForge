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
    source = replace_once(
        source,
        "static int __maybe_unused rk_iommu_suspend(struct device *dev)\n"
        "{\n\tstruct rk_iommu *iommu = dev_get_drvdata(dev);",
        "static int __maybe_unused rk_iommu_suspend(struct device *dev)\n"
        "{\n\tstruct rk_iommu *iommu = dev_get_drvdata(dev);\n"
        '\tdev_dbg(dev, "forge-r2: IOMMU suspend entered\\n");',
    )
    source = replace_once(
        source,
        "\trk_iommu_disable(iommu);\n\treturn 0;\n}\n\n"
        "static int __maybe_unused rk_iommu_resume",
        "\trk_iommu_disable(iommu);\n"
        '\tdev_dbg(dev, "forge-r2: IOMMU suspend returned\\n");\n'
        "\treturn 0;\n}\n\n"
        "static int __maybe_unused rk_iommu_resume",
    )
    path.write_text(source)


def patch_pmu(root: Path) -> None:
    """Propagate idle request writes and prevent unsafe power-down."""
    path = root / "drivers/pmdomain/rockchip/pm-domains.c"
    source = path.read_text()
    source = replace_once(
        source,
        "else if (pd_info->req_w_mask)\n\t\tregmap_write(",
        "else if (pd_info->req_w_mask)\n\t\tret = regmap_write(",
    )
    source = replace_once(
        source,
        "else\n\t\tregmap_update_bits(pmu->regmap, pmu->info->req_offset",
        "else\n\t\tret = regmap_update_bits(pmu->regmap, pmu->info->req_offset",
    )
    source = replace_once(
        source,
        "\twmb();\n\n\t/* Wait util idle_ack = 1 */",
        "\tif (ret)\n\t\treturn ret;\n\n"
        "\twmb();\n\n\t/* Wait util idle_ack = 1 */",
    )
    source = replace_once(
        source,
        "\t\t\trockchip_pmu_set_idle_request(pd, true);",
        "\t\t\tret = rockchip_pmu_set_idle_request(pd, true);\n"
        "\t\t\tif (ret) {\n"
        "\t\t\t\tint recovery = rockchip_pmu_set_idle_request(pd, false);\n"
        "\n\t\t\t\tif (recovery)\n"
        '\t\t\t\t\tdev_err(pmu->dev, "idle recovery failed: %d\\n", recovery);\n'
        "\t\t\t\tgoto out_clocks;\n\t\t\t}",
    )
    source = replace_once(
        source,
        "\t\trockchip_pmu_ungate_clk(pd, false);\n"
        "\t\tclk_bulk_disable(pd->num_clks, pd->clks);",
        "out_clocks:\n\t\trockchip_pmu_ungate_clk(pd, false);\n"
        "\t\tclk_bulk_disable(pd->num_clks, pd->clks);",
    )
    source = replace_once(
        source,
        "\tint ret;\n\n\tmutex_lock(&pmu->mutex);\n\n"
        "\tif (rockchip_pmu_domain_is_on(pd) != power_on)",
        "\tint ret = 0;\n\n\tmutex_lock(&pmu->mutex);\n\n"
        "\tif (rockchip_pmu_domain_is_on(pd) != power_on)",
    )
    source = replace_once(
        source,
        "\tmutex_unlock(&pmu->mutex);\n\treturn 0;\n}\n\n"
        "static int rockchip_pd_power_on",
        "\tmutex_unlock(&pmu->mutex);\n\treturn ret;\n}\n\n"
        "static int rockchip_pd_power_on",
    )
    source = replace_once(
        source,
        "\t\t\trockchip_pmu_set_idle_request(pd, false);\n\n"
        "\t\t\trockchip_pmu_restore_qos(pd);",
        "\t\t\tret = rockchip_pmu_set_idle_request(pd, false);\n"
        "\t\t\tif (ret) {\n"
        '\t\t\t\tdev_err(pmu->dev, "domain %s idle release failed: %d\\n",\n'
        "\t\t\t\t\tpd->genpd.name, ret);\n"
        "\t\t\t\tgoto out_clocks;\n\t\t\t}\n\n"
        "\t\t\trockchip_pmu_restore_qos(pd);",
    )
    source = replace_once(
        source,
        "\t\trockchip_pmu_ungate_clk(pd, true);",
        "\t\tret = rockchip_pmu_ungate_clk(pd, true);\n"
        "\t\tif (ret)\n\t\t\tgoto out_disable_bulk;",
    )
    source = replace_once(
        source,
        "\tregmap_write(pmu->regmap, pmu->info->clk_ungate_offset, val);\n\n"
        "\treturn 0;",
        "\treturn regmap_write(pmu->regmap, pmu->info->clk_ungate_offset, val);",
    )
    source = replace_once(
        source,
        "out_clocks:\n\t\trockchip_pmu_ungate_clk(pd, false);\n"
        "\t\tclk_bulk_disable(pd->num_clks, pd->clks);",
        "out_clocks:\n"
        "\t\t{\n"
        "\t\t\tint gate_ret = rockchip_pmu_ungate_clk(pd, false);\n"
        "\t\t\tif (!ret)\n\t\t\t\tret = gate_ret;\n"
        "\t\t}\n"
        "out_disable_bulk:\n\t\tclk_bulk_disable(pd->num_clks, pd->clks);",
    )
    source = replace_once(source, "static void rockchip_do_pmu_set_power_domain(struct rockchip_pm_domain *pd,\n\t\t\t\t\t     bool on)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tstruct generic_pm_domain *genpd = &pd->genpd;\n\tu32 pd_pwr_offset = pd->info->pwr_offset;\n\tbool is_on, is_mem_on = false;\n\n\tif (pd->info->pwr_mask == 0)\n\t\treturn;\n\n\tif (on && pd->info->mem_status_mask)\n\t\tis_mem_on = rockchip_pmu_domain_is_mem_on(pd);\n\n\tif (pd->info->pwr_w_mask)\n\t\tregmap_write(pmu->regmap, pmu->info->pwr_offset + pd_pwr_offset,\n\t\t\t     on ? pd->info->pwr_w_mask :\n\t\t\t     (pd->info->pwr_mask | pd->info->pwr_w_mask));\n\telse\n\t\tregmap_update_bits(pmu->regmap, pmu->info->pwr_offset + pd_pwr_offset,\n\t\t\t\t   pd->info->pwr_mask, on ? 0 : -1U);\n\n\twmb();\n\n\tif (is_mem_on && rockchip_pmu_domain_mem_reset(pd))\n\t\treturn;\n\n\tif (readx_poll_timeout_atomic(rockchip_pmu_domain_is_on, pd, is_on,\n\t\t\t\t      is_on == on, 0, 10000)) {\n\t\tdev_err(pmu->dev,\n\t\t\t\"failed to set domain '%s', val=%d\\n\",\n\t\t\tgenpd->name, is_on);\n\t\treturn;\n\t}\n}\n", "static int rockchip_do_pmu_set_power_domain(struct rockchip_pm_domain *pd,\n\t\t\t\t\t     bool on)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tstruct generic_pm_domain *genpd = &pd->genpd;\n\tu32 pd_pwr_offset = pd->info->pwr_offset;\n\tbool is_on, is_mem_on = false;\n\tint ret;\n\n\tif (pd->info->pwr_mask == 0)\n\t\treturn 0;\n\n\tif (on && pd->info->mem_status_mask)\n\t\tis_mem_on = rockchip_pmu_domain_is_mem_on(pd);\n\n\tif (pd->info->pwr_w_mask)\n\t\tret = regmap_write(pmu->regmap, pmu->info->pwr_offset + pd_pwr_offset,\n\t\t\t     on ? pd->info->pwr_w_mask :\n\t\t\t     (pd->info->pwr_mask | pd->info->pwr_w_mask));\n\telse\n\t\tret = regmap_update_bits(pmu->regmap, pmu->info->pwr_offset + pd_pwr_offset,\n\t\t\t\t   pd->info->pwr_mask, on ? 0 : -1U);\n\n\tif (ret)\n\t\treturn ret;\n\n\twmb();\n\n\tif (is_mem_on) {\n\t\tret = rockchip_pmu_domain_mem_reset(pd);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}\n\n\tret = readx_poll_timeout_atomic(rockchip_pmu_domain_is_on, pd, is_on,\n\t\t\t\t      is_on == on, 0, 10000);\n\tif (ret) {\n\t\tdev_err(pmu->dev,\n\t\t\t\"failed to set domain '%s', val=%d\\n\",\n\t\t\tgenpd->name, is_on);\n\t}\n\treturn ret;\n}\n")
    source = replace_once(
        source,
        "\t\trockchip_do_pmu_set_power_domain(pd, power_on);",
        "\t\tret = rockchip_do_pmu_set_power_domain(pd, power_on);\n"
        "\t\tif (ret)\n\t\t\tgoto out_clocks;",
    )
    source = replace_once(source, "static int rockchip_pmu_save_qos(struct rockchip_pm_domain *pd)\n{\n\tint i;\n\n\tfor (i = 0; i < pd->num_qos; i++) {\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_PRIORITY,\n\t\t\t    &pd->qos_save_regs[0][i]);\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_MODE,\n\t\t\t    &pd->qos_save_regs[1][i]);\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_BANDWIDTH,\n\t\t\t    &pd->qos_save_regs[2][i]);\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_SATURATION,\n\t\t\t    &pd->qos_save_regs[3][i]);\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_EXTCONTROL,\n\t\t\t    &pd->qos_save_regs[4][i]);\n\t}\n\treturn 0;\n}\n", "static int rockchip_pmu_save_qos(struct rockchip_pm_domain *pd)\n{\n\tint i, ret;\n\n\tfor (i = 0; i < pd->num_qos; i++) {\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_PRIORITY,\n\t\t\t    &pd->qos_save_regs[0][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_MODE,\n\t\t\t    &pd->qos_save_regs[1][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_BANDWIDTH,\n\t\t\t    &pd->qos_save_regs[2][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_SATURATION,\n\t\t\t    &pd->qos_save_regs[3][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_EXTCONTROL,\n\t\t\t    &pd->qos_save_regs[4][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}\n\treturn 0;\n}\n")
    source = replace_once(
        source,
        "\t\t\trockchip_pmu_save_qos(pd);",
        "\t\t\tret = rockchip_pmu_save_qos(pd);\n"
        "\t\t\tif (ret)\n\t\t\t\tgoto out_clocks;",
    )
    source = replace_once(source, "static int rockchip_pmu_restore_qos(struct rockchip_pm_domain *pd)\n{\n\tint i;\n\n\tfor (i = 0; i < pd->num_qos; i++) {\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_PRIORITY,\n\t\t\t     pd->qos_save_regs[0][i]);\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_MODE,\n\t\t\t     pd->qos_save_regs[1][i]);\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_BANDWIDTH,\n\t\t\t     pd->qos_save_regs[2][i]);\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_SATURATION,\n\t\t\t     pd->qos_save_regs[3][i]);\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_EXTCONTROL,\n\t\t\t     pd->qos_save_regs[4][i]);\n\t}\n\n\treturn 0;\n}\n", "static int rockchip_pmu_restore_qos(struct rockchip_pm_domain *pd)\n{\n\tint i, ret;\n\n\tfor (i = 0; i < pd->num_qos; i++) {\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_PRIORITY,\n\t\t\t     pd->qos_save_regs[0][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_MODE,\n\t\t\t     pd->qos_save_regs[1][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_BANDWIDTH,\n\t\t\t     pd->qos_save_regs[2][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_SATURATION,\n\t\t\t     pd->qos_save_regs[3][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_EXTCONTROL,\n\t\t\t     pd->qos_save_regs[4][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}\n\n\treturn 0;\n}\n")
    source = replace_once(
        source,
        "\t\t\trockchip_pmu_restore_qos(pd);",
        "\t\t\tret = rockchip_pmu_restore_qos(pd);\n"
        "\t\t\tif (ret)\n\t\t\t\tgoto out_clocks;",
    )
    source = replace_once(source, "static unsigned int rockchip_pmu_read_ack(struct rockchip_pmu *pmu)\n{\n\tunsigned int val;\n\n\tregmap_read(pmu->regmap, pmu->info->ack_offset, &val);\n\treturn val;\n}\n", "static int rockchip_pmu_read_ack(struct rockchip_pmu *pmu, unsigned int *val)\n{\n\treturn regmap_read(pmu->regmap, pmu->info->ack_offset, val);\n}\n")
    source = replace_once(
        source,
        "\tret = readx_poll_timeout_atomic(rockchip_pmu_read_ack, pmu, val,\n"
        "\t\t\t\t\t(val & pd_info->ack_mask) == target_ack,\n"
        "\t\t\t\t\t0, 10000);",
        "\t{\n\t\tint read_ret;\n"
        "\t\tret = read_poll_timeout_atomic(rockchip_pmu_read_ack, read_ret,\n"
        "\t\t\tread_ret || (val & pd_info->ack_mask) == target_ack,\n"
        "\t\t\t0, 10000, false, pmu, &val);\n"
        "\t\tif (read_ret)\n\t\t\treturn read_ret;\n\t}",
    )
    path.write_text(source)


if __name__ == "__main__":
    main()
    patch_pmu(Path(sys.argv[1]))
