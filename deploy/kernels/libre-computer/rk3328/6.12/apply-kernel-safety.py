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
        "\trk_iommu_disable(iommu);\n\treturn 0;\n}\n\nstatic int __maybe_unused rk_iommu_resume",
        "\trk_iommu_disable(iommu);\n"
        '\tdev_dbg(dev, "forge-r2: IOMMU suspend returned\\n");\n'
        "\treturn 0;\n}\n\n"
        "static int __maybe_unused rk_iommu_resume",
    )
    source = replace_once(
        source,
        "static void rk_iommu_disable(struct rk_iommu *iommu)\n{\n\tint i;",
        "static int rk_iommu_disable(struct rk_iommu *iommu)\n{\n\tint i, ret, cleanup;",
    )
    source = replace_once(
        source,
        "\tif (WARN_ON(clk_bulk_enable(iommu->num_clocks, iommu->clocks)))\n"
        "\t\treturn;\n\trk_iommu_enable_stall(iommu);\n"
        "\trk_iommu_disable_paging(iommu);",
        "\tret = clk_bulk_enable(iommu->num_clocks, iommu->clocks);\n"
        "\tif (ret)\n\t\treturn ret;\n"
        "\tret = rk_iommu_enable_stall(iommu);\n"
        "\tif (ret)\n\t\tgoto out_clocks;\n"
        "\tret = rk_iommu_disable_paging(iommu);\n"
        "\tif (ret)\n\t\tgoto out_stall;",
    )
    source = replace_once(
        source,
        "\trk_iommu_disable_stall(iommu);\n"
        "\tclk_bulk_disable(iommu->num_clocks, iommu->clocks);\n}\n",
        "out_stall:\n\tcleanup = rk_iommu_disable_stall(iommu);\n"
        "\tif (!ret)\n\t\tret = cleanup;\n"
        "out_clocks:\n"
        "\tclk_bulk_disable(iommu->num_clocks, iommu->clocks);\n"
        "\treturn ret;\n}\n",
    )
    source = replace_once(
        source,
        '\tdev_dbg(dev, "forge-r2: IOMMU suspend entered\\n");',
        '\tint ret;\n\n\tdev_dbg(dev, "forge-r2: IOMMU suspend entered\\n");',
    )
    source = replace_once(
        source,
        "\trk_iommu_disable(iommu);\n"
        '\tdev_dbg(dev, "forge-r2: IOMMU suspend returned\\n");\n'
        "\treturn 0;",
        "\tret = rk_iommu_disable(iommu);\n"
        '\tdev_dbg(dev, "forge-r2: IOMMU suspend result=%d\\n", ret);\n'
        "\treturn ret;",
    )
    source = replace_once(
        source,
        "\trk_iommu_disable(iommu);\n\n\tpm_runtime_put(iommu->dev);\n\treturn 0;",
        "\tret = rk_iommu_disable(iommu);\n\tpm_runtime_put(iommu->dev);\n\treturn ret;",
    )
    source = replace_once(
        source,
        "static int __maybe_unused rk_iommu_resume(struct device *dev)\n{\n\tstruct rk_iommu *iommu = dev_get_drvdata(dev);\n\n\tif (iommu->domain == &rk_identity_domain)\n\t\treturn 0;\n\n\treturn rk_iommu_enable(iommu);\n}",
        'static int __maybe_unused rk_iommu_resume(struct device *dev)\n{\n\tstruct rk_iommu *iommu = dev_get_drvdata(dev);\n\tint ret;\n\n\tif (iommu->domain == &rk_identity_domain)\n\t\treturn 0;\n\n\tdev_dbg(dev, "forge-r2: IOMMU resume begin\\n");\n\tret = rk_iommu_enable(iommu);\n\tdev_dbg(dev, "forge-r2: IOMMU resume result=%d\\n", ret);\n\treturn ret;\n}',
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
        "\tif (ret)\n\t\treturn ret;\n\n\twmb();\n\n\t/* Wait util idle_ack = 1 */",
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
        "\t\trockchip_pmu_ungate_clk(pd, false);\n\t\tclk_bulk_disable(pd->num_clks, pd->clks);",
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
        "\tmutex_unlock(&pmu->mutex);\n\treturn 0;\n}\n\nstatic int rockchip_pd_power_on",
        "\tmutex_unlock(&pmu->mutex);\n\treturn ret;\n}\n\nstatic int rockchip_pd_power_on",
    )
    source = replace_once(
        source,
        "\t\t\trockchip_pmu_set_idle_request(pd, false);\n\n\t\t\trockchip_pmu_restore_qos(pd);",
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
        "\t\tret = rockchip_pmu_ungate_clk(pd, true);\n\t\tif (ret)\n\t\t\tgoto out_disable_bulk;",
    )
    source = replace_once(
        source,
        "\tregmap_write(pmu->regmap, pmu->info->clk_ungate_offset, val);\n\n\treturn 0;",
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
    source = replace_once(
        source,
        "static void rockchip_do_pmu_set_power_domain(struct rockchip_pm_domain *pd,\n\t\t\t\t\t     bool on)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tstruct generic_pm_domain *genpd = &pd->genpd;\n\tu32 pd_pwr_offset = pd->info->pwr_offset;\n\tbool is_on, is_mem_on = false;\n\n\tif (pd->info->pwr_mask == 0)\n\t\treturn;\n\n\tif (on && pd->info->mem_status_mask)\n\t\tis_mem_on = rockchip_pmu_domain_is_mem_on(pd);\n\n\tif (pd->info->pwr_w_mask)\n\t\tregmap_write(pmu->regmap, pmu->info->pwr_offset + pd_pwr_offset,\n\t\t\t     on ? pd->info->pwr_w_mask :\n\t\t\t     (pd->info->pwr_mask | pd->info->pwr_w_mask));\n\telse\n\t\tregmap_update_bits(pmu->regmap, pmu->info->pwr_offset + pd_pwr_offset,\n\t\t\t\t   pd->info->pwr_mask, on ? 0 : -1U);\n\n\twmb();\n\n\tif (is_mem_on && rockchip_pmu_domain_mem_reset(pd))\n\t\treturn;\n\n\tif (readx_poll_timeout_atomic(rockchip_pmu_domain_is_on, pd, is_on,\n\t\t\t\t      is_on == on, 0, 10000)) {\n\t\tdev_err(pmu->dev,\n\t\t\t\"failed to set domain '%s', val=%d\\n\",\n\t\t\tgenpd->name, is_on);\n\t\treturn;\n\t}\n}\n",
        "static int rockchip_do_pmu_set_power_domain(struct rockchip_pm_domain *pd,\n\t\t\t\t\t     bool on)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tstruct generic_pm_domain *genpd = &pd->genpd;\n\tu32 pd_pwr_offset = pd->info->pwr_offset;\n\tbool is_on, is_mem_on = false;\n\tint ret;\n\n\tif (pd->info->pwr_mask == 0)\n\t\treturn 0;\n\n\tif (on && pd->info->mem_status_mask)\n\t\tis_mem_on = rockchip_pmu_domain_is_mem_on(pd);\n\n\tif (pd->info->pwr_w_mask)\n\t\tret = regmap_write(pmu->regmap, pmu->info->pwr_offset + pd_pwr_offset,\n\t\t\t     on ? pd->info->pwr_w_mask :\n\t\t\t     (pd->info->pwr_mask | pd->info->pwr_w_mask));\n\telse\n\t\tret = regmap_update_bits(pmu->regmap, pmu->info->pwr_offset + pd_pwr_offset,\n\t\t\t\t   pd->info->pwr_mask, on ? 0 : -1U);\n\n\tif (ret)\n\t\treturn ret;\n\n\twmb();\n\n\tif (is_mem_on) {\n\t\tret = rockchip_pmu_domain_mem_reset(pd);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}\n\n\tret = readx_poll_timeout_atomic(rockchip_pmu_domain_is_on, pd, is_on,\n\t\t\t\t      is_on == on, 0, 10000);\n\tif (ret) {\n\t\tdev_err(pmu->dev,\n\t\t\t\"failed to set domain '%s', val=%d\\n\",\n\t\t\tgenpd->name, is_on);\n\t}\n\treturn ret;\n}\n",
    )
    source = replace_once(
        source,
        "\t\trockchip_do_pmu_set_power_domain(pd, power_on);",
        "\t\tret = rockchip_do_pmu_set_power_domain(pd, power_on);\n"
        "\t\tif (ret)\n\t\t\tgoto out_clocks;",
    )
    source = replace_once(
        source,
        "static int rockchip_pmu_save_qos(struct rockchip_pm_domain *pd)\n{\n\tint i;\n\n\tfor (i = 0; i < pd->num_qos; i++) {\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_PRIORITY,\n\t\t\t    &pd->qos_save_regs[0][i]);\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_MODE,\n\t\t\t    &pd->qos_save_regs[1][i]);\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_BANDWIDTH,\n\t\t\t    &pd->qos_save_regs[2][i]);\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_SATURATION,\n\t\t\t    &pd->qos_save_regs[3][i]);\n\t\tregmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_EXTCONTROL,\n\t\t\t    &pd->qos_save_regs[4][i]);\n\t}\n\treturn 0;\n}\n",
        "static int rockchip_pmu_save_qos(struct rockchip_pm_domain *pd)\n{\n\tint i, ret;\n\n\tfor (i = 0; i < pd->num_qos; i++) {\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_PRIORITY,\n\t\t\t    &pd->qos_save_regs[0][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_MODE,\n\t\t\t    &pd->qos_save_regs[1][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_BANDWIDTH,\n\t\t\t    &pd->qos_save_regs[2][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_SATURATION,\n\t\t\t    &pd->qos_save_regs[3][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_read(pd->qos_regmap[i],\n\t\t\t    QOS_EXTCONTROL,\n\t\t\t    &pd->qos_save_regs[4][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}\n\treturn 0;\n}\n",
    )
    source = replace_once(
        source,
        "\t\t\trockchip_pmu_save_qos(pd);",
        "\t\t\tret = rockchip_pmu_save_qos(pd);\n\t\t\tif (ret)\n\t\t\t\tgoto out_clocks;",
    )
    source = replace_once(
        source,
        "static int rockchip_pmu_restore_qos(struct rockchip_pm_domain *pd)\n{\n\tint i;\n\n\tfor (i = 0; i < pd->num_qos; i++) {\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_PRIORITY,\n\t\t\t     pd->qos_save_regs[0][i]);\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_MODE,\n\t\t\t     pd->qos_save_regs[1][i]);\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_BANDWIDTH,\n\t\t\t     pd->qos_save_regs[2][i]);\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_SATURATION,\n\t\t\t     pd->qos_save_regs[3][i]);\n\t\tregmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_EXTCONTROL,\n\t\t\t     pd->qos_save_regs[4][i]);\n\t}\n\n\treturn 0;\n}\n",
        "static int rockchip_pmu_restore_qos(struct rockchip_pm_domain *pd)\n{\n\tint i, ret;\n\n\tfor (i = 0; i < pd->num_qos; i++) {\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_PRIORITY,\n\t\t\t     pd->qos_save_regs[0][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_MODE,\n\t\t\t     pd->qos_save_regs[1][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_BANDWIDTH,\n\t\t\t     pd->qos_save_regs[2][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_SATURATION,\n\t\t\t     pd->qos_save_regs[3][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = regmap_write(pd->qos_regmap[i],\n\t\t\t     QOS_EXTCONTROL,\n\t\t\t     pd->qos_save_regs[4][i]);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}\n\n\treturn 0;\n}\n",
    )
    source = replace_once(
        source,
        "\t\t\trockchip_pmu_restore_qos(pd);",
        "\t\t\tret = rockchip_pmu_restore_qos(pd);\n\t\t\tif (ret)\n\t\t\t\tgoto out_clocks;",
    )
    source = replace_once(
        source,
        "static unsigned int rockchip_pmu_read_ack(struct rockchip_pmu *pmu)\n{\n\tunsigned int val;\n\n\tregmap_read(pmu->regmap, pmu->info->ack_offset, &val);\n\treturn val;\n}\n",
        "static int rockchip_pmu_read_ack(struct rockchip_pmu *pmu, unsigned int *val)\n{\n\treturn regmap_read(pmu->regmap, pmu->info->ack_offset, val);\n}\n",
    )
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
    source = replace_once(
        source,
        "static bool rockchip_pmu_domain_is_idle(struct rockchip_pm_domain *pd)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tconst struct rockchip_domain_info *pd_info = pd->info;\n\tunsigned int val;\n\n\tregmap_read(pmu->regmap, pmu->info->idle_offset, &val);\n\treturn (val & pd_info->idle_mask) == pd_info->idle_mask;\n}\n",
        "static int rockchip_pmu_domain_is_idle(struct rockchip_pm_domain *pd, bool *state)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tconst struct rockchip_domain_info *pd_info = pd->info;\n\tunsigned int val;\n\tint ret;\n\n\tret = regmap_read(pmu->regmap, pmu->info->idle_offset, &val);\n\tif (ret)\n\t\treturn ret;\n\t*state = (val & pd_info->idle_mask) == pd_info->idle_mask;\n\treturn 0;\n}\n",
    )
    source = replace_once(
        source,
        "static bool rockchip_pmu_domain_is_mem_on(struct rockchip_pm_domain *pd)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tunsigned int val;\n\n\tregmap_read(pmu->regmap,\n\t\t    pmu->info->mem_status_offset + pd->info->mem_offset, &val);\n\n\t/* 1'b0: power on, 1'b1: power off */\n\treturn !(val & pd->info->mem_status_mask);\n}\n",
        "static int rockchip_pmu_domain_is_mem_on(struct rockchip_pm_domain *pd, bool *state)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tunsigned int val;\n\tint ret;\n\n\tret = regmap_read(pmu->regmap,\n\t\t    pmu->info->mem_status_offset + pd->info->mem_offset, &val);\n\n\t/* 1'b0: power on, 1'b1: power off */\n\tif (ret)\n\t\treturn ret;\n\t*state = !(val & pd->info->mem_status_mask);\n\treturn 0;\n}\n",
    )
    source = replace_once(
        source,
        "static bool rockchip_pmu_domain_is_chain_on(struct rockchip_pm_domain *pd)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tunsigned int val;\n\n\tregmap_read(pmu->regmap,\n\t\t    pmu->info->chain_status_offset + pd->info->mem_offset, &val);\n\n\t/* 1'b1: power on, 1'b0: power off */\n\treturn val & pd->info->mem_status_mask;\n}\n",
        "static int rockchip_pmu_domain_is_chain_on(struct rockchip_pm_domain *pd, bool *state)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tunsigned int val;\n\tint ret;\n\n\tret = regmap_read(pmu->regmap,\n\t\t    pmu->info->chain_status_offset + pd->info->mem_offset, &val);\n\n\t/* 1'b1: power on, 1'b0: power off */\n\tif (ret)\n\t\treturn ret;\n\t*state = !!(val & pd->info->mem_status_mask);\n\treturn 0;\n}\n",
    )
    source = replace_once(
        source,
        "static bool rockchip_pmu_domain_is_on(struct rockchip_pm_domain *pd)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tunsigned int val;\n\n\tif (pd->info->repair_status_mask) {\n\t\tregmap_read(pmu->regmap, pmu->info->repair_status_offset, &val);\n\t\t/* 1'b1: power on, 1'b0: power off */\n\t\treturn val & pd->info->repair_status_mask;\n\t}\n\n\t/* check idle status for idle-only domains */\n\tif (pd->info->status_mask == 0)\n\t\treturn !rockchip_pmu_domain_is_idle(pd);\n\n\tregmap_read(pmu->regmap, pmu->info->status_offset, &val);\n\n\t/* 1'b0: power on, 1'b1: power off */\n\treturn !(val & pd->info->status_mask);\n}\n",
        "static int rockchip_pmu_domain_is_on(struct rockchip_pm_domain *pd, bool *state)\n{\n\tstruct rockchip_pmu *pmu = pd->pmu;\n\tunsigned int val;\n\tint ret;\n\tbool idle;\n\n\tif (pd->info->repair_status_mask) {\n\t\tret = regmap_read(pmu->regmap, pmu->info->repair_status_offset, &val);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\t*state = !!(val & pd->info->repair_status_mask);\n\t\treturn 0;\n\t}\n\tif (!pd->info->status_mask) {\n\t\tret = rockchip_pmu_domain_is_idle(pd, &idle);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\t*state = !idle;\n\t\treturn 0;\n\t}\n\tret = regmap_read(pmu->regmap, pmu->info->status_offset, &val);\n\tif (ret)\n\t\treturn ret;\n\t*state = !(val & pd->info->status_mask);\n\treturn 0;\n}\n",
    )
    source = replace_once(
        source,
        "ret = readx_poll_timeout_atomic(rockchip_pmu_domain_is_idle, pd,\n\t\t\t\t\tis_idle, is_idle == idle, 0, 10000);",
        "{\n\t\tint read_ret;\n\t\tret = read_poll_timeout_atomic(rockchip_pmu_domain_is_idle, read_ret,\n\t\t\tread_ret || is_idle == idle, 0, 10000, false, pd, &is_idle);\n\t\tif (read_ret)\n\t\t\treturn read_ret;\n\t}",
    )
    source = replace_once(
        source,
        "ret = readx_poll_timeout_atomic(rockchip_pmu_domain_is_chain_on, pd, is_on,\n\t\t\t\t\tis_on == true, 0, 10000);",
        "{\n\t\tint read_ret;\n\t\tret = read_poll_timeout_atomic(rockchip_pmu_domain_is_chain_on, read_ret,\n\t\t\tread_ret || is_on == true, 0, 10000, false, pd, &is_on);\n\t\tif (read_ret)\n\t\t\treturn read_ret;\n\t}",
    )
    source = replace_once(
        source,
        "ret = readx_poll_timeout_atomic(rockchip_pmu_domain_is_mem_on, pd, is_on,\n\t\t\t\t\tis_on == false, 0, 10000);",
        "{\n\t\tint read_ret;\n\t\tret = read_poll_timeout_atomic(rockchip_pmu_domain_is_mem_on, read_ret,\n\t\t\tread_ret || is_on == false, 0, 10000, false, pd, &is_on);\n\t\tif (read_ret)\n\t\t\treturn read_ret;\n\t}",
    )
    source = replace_once(
        source,
        "ret = readx_poll_timeout_atomic(rockchip_pmu_domain_is_mem_on, pd, is_on,\n\t\t\t\t\tis_on == true, 0, 10000);",
        "{\n\t\tint read_ret;\n\t\tret = read_poll_timeout_atomic(rockchip_pmu_domain_is_mem_on, read_ret,\n\t\t\tread_ret || is_on == true, 0, 10000, false, pd, &is_on);\n\t\tif (read_ret)\n\t\t\treturn read_ret;\n\t}",
    )
    source = replace_once(
        source,
        "ret = readx_poll_timeout_atomic(rockchip_pmu_domain_is_on, pd, is_on,\n\t\t\t\t      is_on == on, 0, 10000);",
        "{\n\t\tint read_ret;\n\t\tret = read_poll_timeout_atomic(rockchip_pmu_domain_is_on, read_ret,\n\t\t\tread_ret || is_on == on, 0, 10000, false, pd, &is_on);\n\t\tif (read_ret)\n\t\t\treturn read_ret;\n\t}",
    )
    source = replace_once(
        source,
        "\tif (on && pd->info->mem_status_mask)\n\t\tis_mem_on = rockchip_pmu_domain_is_mem_on(pd);",
        "\tif (on && pd->info->mem_status_mask) {\n\t\tret = rockchip_pmu_domain_is_mem_on(pd, &is_mem_on);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}",
    )
    source = replace_once(
        source,
        "\tint ret = 0;\n\n\tmutex_lock(&pmu->mutex);\n\n\tif (rockchip_pmu_domain_is_on(pd) != power_on) {",
        "\tint ret = 0;\n\tbool is_on;\n\n\tmutex_lock(&pmu->mutex);\n\tret = rockchip_pmu_domain_is_on(pd, &is_on);\n\tif (ret) {\n\t\tmutex_unlock(&pmu->mutex);\n\t\treturn ret;\n\t}\n\n\tif (is_on != power_on) {",
    )
    source = replace_once(
        source,
        "\tpm_genpd_init(&pd->genpd, NULL,\n\t\t      !rockchip_pmu_domain_is_on(pd) ||\n\t\t      (pd->info->mem_status_mask && !rockchip_pmu_domain_is_mem_on(pd)));",
        "\t{\n\t\tbool is_on, mem_on = true;\n\t\terror = rockchip_pmu_domain_is_on(pd, &is_on);\n\t\tif (error)\n\t\t\tgoto err_unprepare_clocks;\n\t\tif (pd->info->mem_status_mask) {\n\t\t\terror = rockchip_pmu_domain_is_mem_on(pd, &mem_on);\n\t\t\tif (error)\n\t\t\t\tgoto err_unprepare_clocks;\n\t\t}\n\t\terror = pm_genpd_init(&pd->genpd, NULL, !is_on || !mem_on);\n\t\tif (error)\n\t\t\tgoto err_unprepare_clocks;\n\t}",
    )
    source = replace_once(
        source,
        "\tif (!rockchip_pmu_domain_is_on(pd)) {\n\t\tret = -EHOSTDOWN;\n\t\tgoto out_unlock;\n\t}",
        "\t{\n\t\tbool is_on;\n\t\tret = rockchip_pmu_domain_is_on(pd, &is_on);\n\t\tif (ret)\n\t\t\tgoto out_unlock;\n\t\tif (!is_on) {\n\t\t\tret = -EHOSTDOWN;\n\t\t\tgoto out_unlock;\n\t\t}\n\t}",
    )
    source = replace_once(
        source,
        "\tregmap_write(pmu->regmap, pmu->info->mem_pwr_offset + pd->info->pwr_offset,\n\t\t     (pd->info->pwr_mask | pd->info->pwr_w_mask));\n",
        "\tret = regmap_write(pmu->regmap, pmu->info->mem_pwr_offset + pd->info->pwr_offset,\n\t\t     (pd->info->pwr_mask | pd->info->pwr_w_mask));\n\tif (ret)\n\t\treturn ret;\n",
    )
    source = replace_once(
        source,
        "\tregmap_write(pmu->regmap, pmu->info->mem_pwr_offset + pd->info->pwr_offset,\n\t\t     pd->info->pwr_w_mask);\n",
        "\tret = regmap_write(pmu->regmap, pmu->info->mem_pwr_offset + pd->info->pwr_offset,\n\t\t     pd->info->pwr_w_mask);\n\tif (ret)\n\t\treturn ret;\n",
    )
    source = replace_once(
        source,
        "struct rockchip_pm_domain {\n\tstruct generic_pm_domain genpd;",
        "struct rockchip_pm_domain {\n\tstruct generic_pm_domain genpd;\n"
        "\tint transition_error; /* Protected by pmu->mutex. */",
    )
    source = replace_once(
        source,
        "\tmutex_lock(&pmu->mutex);\n\tret = rockchip_pmu_domain_is_on(pd, &is_on);",
        "\tmutex_lock(&pmu->mutex);\n"
        "\tif (pd->transition_error) {\n"
        "\t\tret = pd->transition_error;\n"
        "\t\tmutex_unlock(&pmu->mutex);\n"
        "\t\treturn ret;\n\t}\n"
        "\tret = rockchip_pmu_domain_is_on(pd, &is_on);",
    )
    source = replace_once(
        source,
        "\tmutex_unlock(&pmu->mutex);\n\treturn ret;\n}\n\nstatic int rockchip_pd_power_on",
        "\tif (ret) {\n"
        "\t\tpd->transition_error = ret;\n"
        '\t\tdev_err(pmu->dev, "forge-r2: domain %s transition to %d failed: %d; quarantined\\n",\n'
        "\t\t\tpd->genpd.name, power_on, ret);\n"
        "\t}\n"
        "\tmutex_unlock(&pmu->mutex);\n\treturn ret;\n}\n\n"
        "static int rockchip_pd_power_on",
    )
    source = replace_once(
        source,
        "\tmutex_lock(&pmu->mutex);\n\n\t{\n\t\tbool is_on;",
        "\tmutex_lock(&pmu->mutex);\n"
        "\tif (pd->transition_error) {\n"
        "\t\tret = pd->transition_error;\n"
        "\t\tgoto out_unlock;\n\t}\n\n"
        "\t{\n\t\tbool is_on;",
    )
    source = replace_once(
        source,
        "\t\tret = rockchip_pmu_ungate_clk(pd, true);",
        '\t\tdev_dbg(pmu->dev, "forge-r2: %s ungate begin\\n", pd->genpd.name);\n\t\tret = rockchip_pmu_ungate_clk(pd, true);\n\t\tdev_dbg(pmu->dev, "forge-r2: %s ungate result=%d\\n", pd->genpd.name, ret);',
    )
    source = replace_once(
        source,
        "\t\t\tret = rockchip_pmu_save_qos(pd);",
        '\t\t\tdev_dbg(pmu->dev, "forge-r2: %s save QoS begin\\n", pd->genpd.name);\n\t\t\tret = rockchip_pmu_save_qos(pd);\n\t\t\tdev_dbg(pmu->dev, "forge-r2: %s save QoS result=%d\\n", pd->genpd.name, ret);',
    )
    source = replace_once(
        source,
        "\t\tret = rockchip_do_pmu_set_power_domain(pd, power_on);",
        '\t\tdev_dbg(pmu->dev, "forge-r2: %s power control begin\\n", pd->genpd.name);\n\t\tret = rockchip_do_pmu_set_power_domain(pd, power_on);\n\t\tdev_dbg(pmu->dev, "forge-r2: %s power control result=%d\\n", pd->genpd.name, ret);',
    )
    source = replace_once(
        source,
        "\t\t\tret = rockchip_pmu_restore_qos(pd);",
        '\t\t\tdev_dbg(pmu->dev, "forge-r2: %s restore QoS begin\\n", pd->genpd.name);\n\t\t\tret = rockchip_pmu_restore_qos(pd);\n\t\t\tdev_dbg(pmu->dev, "forge-r2: %s restore QoS result=%d\\n", pd->genpd.name, ret);',
    )
    path.write_text(source)


if __name__ == "__main__":
    main()
    patch_pmu(Path(sys.argv[1]))
