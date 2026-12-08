"""Apply checked runtime safety corrections to the captured MPP source."""

from pathlib import Path
import sys


REPLACEMENTS = {
    "mpp_common.c": [
        [
            "\tpm_runtime_get_sync(mpp->dev);\n\tpm_stay_awake(mpp->dev);",
            "\tint ret = pm_runtime_resume_and_get(mpp->dev);\n\n\tif (ret < 0)\n\t\treturn ret;\n\tpm_stay_awake(mpp->dev);"
        ],
        [
            "\tmpp_power_on(mpp);\n\tmpp_debug_func",
            "\tret = mpp_power_on(mpp);\n\tif (ret) {\n\t\tmpp_reset_up_read(mpp->reset_group);\n\t\treturn ret;\n\t}\n\tmpp_debug_func"
        ],
        [
            "\t\tpm_runtime_get_sync(dev);\n\t\tif (mpp->hw_ops->clk_on)",
            "\t\tret = pm_runtime_resume_and_get(dev);\n\t\tif (ret < 0) {\n\t\t\tif (mpp->hw_ops->exit)\n\t\t\t\tmpp->hw_ops->exit(mpp);\n\t\t\tgoto failed;\n\t\t}\n\t\tif (mpp->hw_ops->clk_on)"
        ],
        [
            "failed:\n\tmpp_detach_workqueue(mpp);\n\tdevice_init_wakeup(dev, false);",
            "failed:\n\tmpp_iommu_remove(mpp->iommu_info);\n\tmpp->iommu_info = NULL;\n\tmpp_detach_workqueue(mpp);\n\tdevice_init_wakeup(dev, false);"
        ]
    ],
    "mpp_common.h": [
        [
            "\tif (rst)\n\t\treset_control_assert(rst);\n\n\treturn 0;",
            "\tif (IS_ERR(rst))\n\t\treturn PTR_ERR(rst);\n\treturn rst ? reset_control_assert(rst) : 0;"
        ],
        [
            "\tif (rst)\n\t\treset_control_deassert(rst);\n\n\treturn 0;",
            "\tif (IS_ERR(rst))\n\t\treturn PTR_ERR(rst);\n\treturn rst ? reset_control_deassert(rst) : 0;"
        ]
    ],
    "mpp_iommu.c": [
        [
            "\tstruct mpp_iommu_info *last_info;\n\n\tif (!info)",
            "\tstruct mpp_iommu_info *last_info;\n\tint ret;\n\n\tif (!info)"
        ],
        [
            "\tinfo->queue->last_iommu_info = info;\n\n\tif (info->domain == iommu_get_domain_for_dev(info->dev))\n\t\treturn 0;\n\n\treturn iommu_attach_group(info->domain, info->group);",
            "\tinfo->queue->last_iommu_info = NULL;\n\tif (info->domain != iommu_get_domain_for_dev(info->dev)) {\n\t\tret = iommu_attach_group(info->domain, info->group);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}\n\tinfo->queue->last_iommu_info = info;\n\treturn 0;"
        ],
        [
            "\tbuffer->iova = sg_dma_address(sgt->sgl);",
            "\tif (sgt->nents != 1 || !sgt->sgl || !sg_dma_len(sgt->sgl)) {\n\t\tret = -EINVAL;\n\t\tdma_buf_unmap_attachment_unlocked(attach, sgt, buffer->dir);\n\t\tgoto fail_map;\n\t}\n\tbuffer->iova = sg_dma_address(sgt->sgl);"
        ],
        [
            "fail_attach:\n\tmutex_lock(&dma->list_mutex);",
            "fail_attach:\n\tbuffer->dmabuf = NULL;\n\tmutex_lock(&dma->list_mutex);"
        ]
    ],
    "mpp_rkvdec.c": [
        [
            "\t\t\tmpp_power_on(mpp);\n\t\t\tmpp_dev_reset(mpp);",
            "\t\t\tif (mpp_power_on(mpp))\n\t\t\t\treturn NULL;\n\t\t\tmpp_dev_reset(mpp);"
        ]
    ]
}


def main() -> None:
    """Check all source anchors before writing any corrected files."""
    root = Path(sys.argv[1]) / "drivers/video/rockchip/mpp"
    updated: dict[Path, str] = {}
    for name, replacements in REPLACEMENTS.items():
        path = root / name
        source = path.read_text()
        for old, new in replacements:
            if source.count(old) != 1:
                raise SystemExit(f"Unexpected source in {name}: {old}")
            source = source.replace(old, new)
        updated[path] = source
    for path, source in updated.items():
        path.write_text(source)


if __name__ == "__main__":
    main()
