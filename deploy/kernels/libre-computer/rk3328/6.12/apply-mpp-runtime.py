"""Apply checked runtime safety corrections to the captured MPP source."""

import sys
from pathlib import Path


REPLACEMENTS = {
    "mpp_common.c": [
        [
            "\tpm_runtime_get_sync(mpp->dev);\n\tpm_stay_awake(mpp->dev);",
            "\tint ret = pm_runtime_resume_and_get(mpp->dev);\n\n\tif (ret < 0)\n\t\treturn ret;\n\tpm_stay_awake(mpp->dev);",
        ],
        [
            "\tmpp_power_on(mpp);\n\tmpp_debug_func",
            "\tret = mpp_power_on(mpp);\n\tif (ret) {\n\t\tmpp_reset_up_read(mpp->reset_group);\n\t\treturn ret;\n\t}\n\tmpp_debug_func",
        ],
        [
            "\t\tpm_runtime_get_sync(dev);\n\t\tif (mpp->hw_ops->clk_on)",
            "\t\tret = pm_runtime_resume_and_get(dev);\n\t\tif (ret < 0) {\n\t\t\tif (mpp->hw_ops->exit)\n\t\t\t\tmpp->hw_ops->exit(mpp);\n\t\t\tgoto failed;\n\t\t}\n\t\tif (mpp->hw_ops->clk_on)",
        ],
        [
            "failed:\n\tmpp_detach_workqueue(mpp);\n\tdevice_init_wakeup(dev, false);",
            "failed:\n\tmpp_iommu_remove(mpp->iommu_info);\n\tmpp->iommu_info = NULL;\n\tmpp_detach_workqueue(mpp);\n\tdevice_init_wakeup(dev, false);",
        ],
        [
            "\t\tif (mpp_task_run(task_mpp, task))\n\t\t\tmpp_taskqueue_pop_running(queue, task);\n\t\telse\n\t\t\tgoto again;",
            "\t\tif (mpp_task_run(task_mpp, task)) {\n\t\t\tset_bit(TASK_STATE_ABORT, &task->state);\n\t\t\tset_bit(TASK_STATE_DONE, &task->state);\n\t\t\twake_up(&task->wait);\n\t\t\tmpp_taskqueue_pop_running(queue, task);\n\t\t} else\n\t\t\tgoto again;",
        ],
        [
            '\tif (ret == -ERESTARTSYS)\n\t\tmpp_err("wait task break by signal\\n");\n\n\tif (mpp->dev_ops->result)',
            "\tif (ret)\n\t\treturn ret;\n\tif (test_bit(TASK_STATE_ABORT, &task->state)) {\n\t\tmpp_session_pop_pending(session, task);\n\t\treturn -EIO;\n\t}\n\n\tif (mpp->dev_ops->result)",
        ],
        [
            "int mpp_dev_reset(struct mpp_dev *mpp)\n{\n\tdev_info",
            "int mpp_dev_reset(struct mpp_dev *mpp)\n{\n\tint ret = 0;\n\n\tdev_info",
        ],
        [
            "\tif (mpp->hw_ops->reset)\n\t\tmpp->hw_ops->reset(mpp);",
            "\tif (mpp->hw_ops->reset)\n\t\tret = mpp->hw_ops->reset(mpp);",
        ],
        [
            "\tmpp_iommu_refresh(mpp->iommu_info, mpp->dev);\n\n\tmpp_reset_up_write",
            "\tif (!ret)\n\t\tret = mpp_iommu_refresh(mpp->iommu_info, mpp->dev);\n\tif (ret)\n\t\tatomic_inc(&mpp->reset_request);\n\n\tmpp_reset_up_write",
        ],
        [
            '\tdev_info(mpp->dev, "reset done\\n");\n\n\treturn 0;',
            '\tif (ret)\n\t\tdev_err(mpp->dev, "reset failed: %d\\n", ret);\n\telse\n\t\tdev_info(mpp->dev, "reset done\\n");\n\n\treturn ret;',
        ],
        [
            "\tif (atomic_read(&mpp->reset_request) > 0)\n\t\tmpp_dev_reset(mpp);\n\tmpp_power_off(mpp);",
            "\tif (atomic_read(&mpp->reset_request) > 0 && mpp_dev_reset(mpp))\n\t\tset_bit(TASK_STATE_ABORT, &task->state);\n\tmpp_power_off(mpp);",
        ],
        [
            "\t\t\tret = mpp_dma_session_destroy(session->dma);\n\t\t\tmpp_iommu_up_write(mpp->iommu_info);",
            "\t\t\tret = mpp_dma_session_destroy(session->dma);\n\t\t\tif (!ret)\n\t\t\t\tsession->dma = NULL;\n\t\t\tmpp_iommu_up_write(mpp->iommu_info);",
        ],
        [
            "\tif (ret)\n\t\tatomic_inc(&mpp->reset_request);",
            "\tif (ret) {\n\t\tWRITE_ONCE(mpp->recovery_failed, true);\n\t\tatomic_inc(&mpp->reset_request);\n\t}",
        ],
        [
            "\tstruct mpp_session *session = task->session;\n\n\tmpp_debug_enter();\n\n\tif (mpp->srv->timing_en)",
            "\tstruct mpp_session *session = task->session;\n\n\tif (READ_ONCE(mpp->recovery_failed) ||\n\t    atomic_read(&mpp->srv->shutdown_request))\n\t\treturn -EIO;\n\n\tmpp_debug_enter();\n\n\tif (mpp->srv->timing_en)",
        ],
        [
            "\t\t\tret = mpp_dma_session_destroy(session->dma);\n\t\t\tif (!ret)\n\t\t\t\tsession->dma = NULL;",
            "\t\t\t{\n\t\t\t\tstruct mpp_dma_session *replacement;\n\n\t\t\t\treplacement = mpp_dma_session_create(mpp->dev,\n\t\t\t\t\t\t\tmpp->session_max_buffers);\n\t\t\t\tif (!replacement) {\n\t\t\t\t\tret = -ENOMEM;\n\t\t\t\t} else {\n\t\t\t\t\tret = mpp_dma_session_destroy(session->dma);\n\t\t\t\t\tif (!ret)\n\t\t\t\t\t\tsession->dma = replacement;\n\t\t\t\t\telse\n\t\t\t\t\t\tmpp_dma_session_destroy(replacement);\n\t\t\t\t}\n\t\t\t}",
        ],
    ],
    "mpp_common.h": [
        [
            "\tif (rst)\n\t\treset_control_assert(rst);\n\n\treturn 0;",
            "\tif (IS_ERR(rst))\n\t\treturn PTR_ERR(rst);\n\treturn rst ? reset_control_assert(rst) : 0;",
        ],
        [
            "\tif (rst)\n\t\treset_control_deassert(rst);\n\n\treturn 0;",
            "\tif (IS_ERR(rst))\n\t\treturn PTR_ERR(rst);\n\treturn rst ? reset_control_deassert(rst) : 0;",
        ],
        [
            "\tatomic_t reset_request;\n\tatomic_t session_index;",
            "\tatomic_t reset_request;\n\tbool recovery_failed;\n\tatomic_t session_index;",
        ],
    ],
    "mpp_iommu.c": [
        [
            "\tstruct mpp_iommu_info *last_info;\n\n\tif (!info)",
            "\tstruct mpp_iommu_info *last_info;\n\tint ret;\n\n\tif (!info)",
        ],
        [
            "\tinfo->queue->last_iommu_info = info;\n\n\tif (info->domain == iommu_get_domain_for_dev(info->dev))\n\t\treturn 0;\n\n\treturn iommu_attach_group(info->domain, info->group);",
            "\tinfo->queue->last_iommu_info = NULL;\n\tif (info->domain != iommu_get_domain_for_dev(info->dev)) {\n\t\tret = iommu_attach_group(info->domain, info->group);\n\t\tif (ret)\n\t\t\treturn ret;\n\t}\n\tinfo->queue->last_iommu_info = info;\n\treturn 0;",
        ],
        [
            "\tbuffer->iova = sg_dma_address(sgt->sgl);",
            "\tif (sgt->nents != 1 || !sgt->sgl || !sg_dma_len(sgt->sgl)) {\n\t\tret = -EINVAL;\n\t\tdma_buf_unmap_attachment_unlocked(attach, sgt, buffer->dir);\n\t\tgoto fail_map;\n\t}\n\tbuffer->iova = sg_dma_address(sgt->sgl);",
        ],
        [
            "fail_attach:\n\tmutex_lock(&dma->list_mutex);",
            "fail_attach:\n\tbuffer->dmabuf = NULL;\n\tmutex_lock(&dma->list_mutex);",
        ],
        [
            "struct mpp_dma_buffer *\nmpp_dma_find_buffer_fd(struct mpp_dma_session *dma, int fd)",
            "static struct mpp_dma_buffer *\nmpp_dma_find_buffer_locked(struct mpp_dma_session *dma, int fd)",
        ],
        [
            "\tmutex_lock(&dma->list_mutex);\n\tlist_for_each_entry_safe(buffer, n,\n\t\t\t\t &dma->used_list, link)",
            "\tlockdep_assert_held(&dma->list_mutex);\n\tlist_for_each_entry_safe(buffer, n,\n\t\t\t\t &dma->used_list, link)",
        ],
        [
            "\tmutex_unlock(&dma->list_mutex);\n\tdma_buf_put(dmabuf);\n\n\treturn out;\n}",
            "\tdma_buf_put(dmabuf);\n\n\treturn out;\n}\n\nstruct mpp_dma_buffer *\nmpp_dma_find_buffer_fd(struct mpp_dma_session *dma, int fd)\n{\n\tstruct mpp_dma_buffer *buffer;\n\n\tmutex_lock(&dma->list_mutex);\n\tbuffer = mpp_dma_find_buffer_locked(dma, fd);\n\tmutex_unlock(&dma->list_mutex);\n\treturn buffer;\n}",
        ],
        [
            "\tbuffer = mpp_dma_find_buffer_fd(dma, fd);\n\tif (IS_ERR_OR_NULL(buffer)) {",
            "\tmutex_lock(&dma->list_mutex);\n\tbuffer = mpp_dma_find_buffer_locked(dma, fd);\n\tif (IS_ERR_OR_NULL(buffer)) {\n\t\tmutex_unlock(&dma->list_mutex);",
        ],
        [
            "\tmutex_lock(&dma->list_mutex);\n\tkref_put(&buffer->ref, mpp_dma_release_buffer);\n\tmutex_unlock(&dma->list_mutex);\n\n\treturn 0;\n}\n\nstruct mpp_dma_buffer *",
            "\tkref_put(&buffer->ref, mpp_dma_release_buffer);\n\tmutex_unlock(&dma->list_mutex);\n\n\treturn 0;\n}\n\nstruct mpp_dma_buffer *",
        ],
        [
            '\tbuffer = mpp_dma_find_buffer_fd(dma, fd);\n\tif (!IS_ERR_OR_NULL(buffer)) {\n\t\tif (kref_get_unless_zero(&buffer->ref))\n\t\t\treturn buffer;\n\t\tdev_dbg(dma->dev, "missing the fd %d\\n", fd);\n\t}',
            "\tmutex_lock(&dma->list_mutex);\n\tbuffer = mpp_dma_find_buffer_locked(dma, fd);\n\tif (buffer && kref_get_unless_zero(&buffer->ref)) {\n\t\tmutex_unlock(&dma->list_mutex);\n\t\treturn buffer;\n\t}\n\tmutex_unlock(&dma->list_mutex);",
        ],
        [
            "\tdma_buf_unmap_attachment_unlocked(buffer->attach, buffer->sgt, buffer->dir);",
            "\tif (buffer->vaddr)\n\t\tmpp_dma_unmap_kernel(buffer->dma, buffer);\n\tdma_buf_unmap_attachment_unlocked(buffer->attach, buffer->sgt, buffer->dir);",
        ],
        [
            "\tbuffer->vaddr = map.vaddr;\n\n\treturn 0;",
            "\tif (map.is_iomem) {\n\t\tdma_buf_vunmap_unlocked(dmabuf, &map);\n\t\tret = -EOPNOTSUPP;\n\t\tgoto failed_vmap;\n\t}\n\tbuffer->vaddr = map.vaddr;\n\n\treturn 0;",
        ],
        [
            "\tmutex_lock(&dma->list_mutex);\n\tlist_for_each_entry_safe(buffer, n,\n\t\t\t\t &dma->used_list,\n\t\t\t\t link) {\n\t\tkref_put(&buffer->ref, mpp_dma_release_buffer);\n\t}",
            "\tmutex_lock(&dma->list_mutex);\n\t/* Do not free the embedded buffer pool while a task owns a reference. */\n\tlist_for_each_entry(buffer, &dma->used_list, link) {\n\t\tif (kref_read(&buffer->ref) != 1)\n\t\t\tgoto busy;\n\t}\n\tlist_for_each_entry(buffer, &dma->static_list, link) {\n\t\tif (kref_read(&buffer->ref) != 1)\n\t\t\tgoto busy;\n\t}\n\tlist_for_each_entry_safe(buffer, n,\n\t\t\t\t &dma->used_list,\n\t\t\t\t link) {\n\t\tkref_put(&buffer->ref, mpp_dma_release_buffer);\n\t}",
        ],
        [
            "\tkfree(dma);\n\n\treturn 0;\n}",
            '\tkfree(dma);\n\n\treturn 0;\nbusy:\n\tmutex_unlock(&dma->list_mutex);\n\tdev_err(dma->dev, "DMA session still has outstanding references\\n");\n\treturn -EBUSY;\n}',
        ],
        [
            "\tif (buffer && kref_get_unless_zero(&buffer->ref)) {",
            "\tif (!IS_ERR_OR_NULL(buffer) && kref_get_unless_zero(&buffer->ref)) {",
        ],
        [
            "\tif (!static_use && !IS_ENABLED(CONFIG_DMABUF_CACHE))\n\t\t/* Increase the reference for used outside the buffer pool */",
            "\tif (!static_use)\n\t\t/* The pool and the importing task own separate references. */",
        ],
        [
            "\t/* Do not free the embedded buffer pool while a task owns a reference. */\n\tlist_for_each_entry(buffer, &dma->used_list, link) {\n\t\tif (kref_read(&buffer->ref) != 1)\n\t\t\tgoto busy;\n\t}\n\tlist_for_each_entry(buffer, &dma->static_list, link) {\n\t\tif (kref_read(&buffer->ref) != 1)\n\t\t\tgoto busy;\n\t}",
            "\tif (dma->closing) {\n\t\tmutex_unlock(&dma->list_mutex);\n\t\treturn -ESHUTDOWN;\n\t}\n\tdma->closing = true;",
        ],
        [
            '\tmutex_unlock(&dma->list_mutex);\n\n\tkfree(dma);\n\n\treturn 0;\nbusy:\n\tmutex_unlock(&dma->list_mutex);\n\tdev_err(dma->dev, "DMA session still has outstanding references\\n");\n\treturn -EBUSY;',
            "\tif (dma->buffer_count) {\n\t\tmutex_unlock(&dma->list_mutex);\n\t\treturn 0;\n\t}\n\tmutex_unlock(&dma->list_mutex);\n\tput_device(dma->dev);\n\tkfree(dma);\n\treturn 0;",
        ],
        [
            "int mpp_dma_release(struct mpp_dma_session *dma,\n\t\t    struct mpp_dma_buffer *buffer)\n{\n\tmutex_lock(&dma->list_mutex);\n\tkref_put(&buffer->ref, mpp_dma_release_buffer);\n\tmutex_unlock(&dma->list_mutex);",
            "int mpp_dma_release(struct mpp_dma_session *dma,\n\t\t    struct mpp_dma_buffer *buffer)\n{\n\tbool destroy;\n\n\tdma = buffer->dma;\n\tmutex_lock(&dma->list_mutex);\n\tkref_put(&buffer->ref, mpp_dma_release_buffer);\n\tdestroy = dma->closing && !dma->buffer_count;\n\tmutex_unlock(&dma->list_mutex);\n\tif (destroy) {\n\t\tput_device(dma->dev);\n\t\tkfree(dma);\n\t}",
        ],
        ["\tdma->dev = dev;\n\n\treturn dma;", "\tdma->dev = get_device(dev);\n\n\treturn dma;"],
        [
            "\tmutex_lock(&dma->list_mutex);\n\tbuffer = mpp_dma_find_buffer_locked(dma, fd);\n\tif (!IS_ERR_OR_NULL(buffer) && kref_get_unless_zero(&buffer->ref)) {",
            "\tmutex_lock(&dma->list_mutex);\n\tif (dma->closing) {\n\t\tmutex_unlock(&dma->list_mutex);\n\t\treturn ERR_PTR(-ESHUTDOWN);\n\t}\n\tbuffer = mpp_dma_find_buffer_locked(dma, fd);\n\tif (!IS_ERR_OR_NULL(buffer) && kref_get_unless_zero(&buffer->ref)) {",
        ],
    ],
    "mpp_rkvdec.c": [
        [
            "\t\t\tmpp_power_on(mpp);\n\t\t\tmpp_dev_reset(mpp);",
            "\t\t\tif (mpp_power_on(mpp))\n\t\t\t\treturn NULL;\n\t\t\tmpp_dev_reset(mpp);",
        ]
    ],
    "mpp_vepu2.c": [
        [
            "\tstruct vepu_ccu *ccu = enc->ccu;\n\n\tmpp_write(mpp, VEPU2_REG_ENC_EN, 0);",
            "\tstruct vepu_ccu *ccu = enc->ccu;\n\tint ret, err;\n\n\tmpp_write(mpp, VEPU2_REG_ENC_EN, 0);",
        ],
        [
            "\t\tmpp_pmu_idle_request(mpp, true);\n\t\tmpp_safe_reset(enc->rst_a);\n\t\tmpp_safe_reset(enc->rst_h);\n\t\tudelay(5);\n\t\tmpp_safe_unreset(enc->rst_a);\n\t\tmpp_safe_unreset(enc->rst_h);\n\t\tmpp_pmu_idle_request(mpp, false);",
            "\t\tret = mpp_pmu_idle_request(mpp, true);\n\t\tif (ret)\n\t\t\treturn ret;\n\t\tret = mpp_safe_reset(enc->rst_a);\n\t\tif (!ret)\n\t\t\tret = mpp_safe_reset(enc->rst_h);\n\t\tudelay(5);\n\t\terr = mpp_safe_unreset(enc->rst_a);\n\t\tif (!ret)\n\t\t\tret = err;\n\t\terr = mpp_safe_unreset(enc->rst_h);\n\t\tif (!ret)\n\t\t\tret = err;\n\t\terr = mpp_pmu_idle_request(mpp, false);\n\t\tif (!ret)\n\t\t\tret = err;\n\t\tif (ret)\n\t\t\treturn ret;",
        ],
        [
            "\t\tmpp_dev_remove(&enc->mpp);\n\t\tvepu_procfs_remove(&enc->mpp);",
            "\t\tdevm_free_irq(dev, mpp->irq, mpp);\n\t\tmpp_dev_remove(&enc->mpp);\n\t\tvepu_procfs_remove(&enc->mpp);",
        ],
        [
            "\t\tmpp_dev_remove(mpp);\n\t\tvepu_procfs_remove(mpp);",
            "\t\t/* Unregister this shared IRQ handler and wait for completion. */\n\t\tdevm_free_irq(dev, mpp->irq, mpp);\n\t\tmpp_dev_remove(mpp);\n\t\tvepu_procfs_remove(mpp);",
        ],
    ],
    "mpp_service.c": [
        [
            '\tdev_info(dev, "remove device\\n");\n\n\tfor (i = 0; i < srv->taskqueue_cnt; i++) {',
            '\tdev_info(dev, "remove device\\n");\n\tatomic_inc(&srv->shutdown_request);\n\n\tfor (i = 0; i < srv->taskqueue_cnt; i++) {',
        ],
        [
            "\t\t\tkthread_flush_worker(&queue->worker);\n\t\t\tkthread_stop(queue->kworker_task);",
            "\t\t\t/* Keep the worker alive while IRQ/timeout completion drains tasks. */\n\t\t\tfor (;;) {\n\t\t\t\tbool pending, running;\n\t\t\t\tunsigned long flags;\n\n\t\t\t\tkthread_flush_worker(&queue->worker);\n\t\t\t\tmutex_lock(&queue->pending_lock);\n\t\t\t\tpending = !list_empty(&queue->pending_list);\n\t\t\t\tspin_lock_irqsave(&queue->running_lock, flags);\n\t\t\t\trunning = !list_empty(&queue->running_list);\n\t\t\t\tspin_unlock_irqrestore(&queue->running_lock, flags);\n\t\t\t\tmutex_unlock(&queue->pending_lock);\n\t\t\t\tif (!pending && !running)\n\t\t\t\t\tbreak;\n\t\t\t\tmsleep(20);\n\t\t\t}\n\t\t\tkthread_stop(queue->kworker_task);",
        ],
    ],
    "mpp_iommu.h": [
        [
            "\tint buffer_count;\n\n\tstruct device *dev;",
            "\tint buffer_count;\n\tbool closing;\n\n\tstruct device *dev;",
        ]
    ],
}


# Additional probe-unwind and lifecycle guards.
REPLACEMENTS["mpp_iommu.c"].extend(
    [
        [
            "\tif (!info)\n\t\treturn 0;\n\n\t/* if iommu shared, ensure current device's domain, then remove correctly */",
            "\tif (IS_ERR_OR_NULL(info))\n\t\treturn 0;\n\n\t/* if iommu shared, ensure current device's domain, then remove correctly */",
        ],
        [
            "\tif (!np || !of_device_is_available(np)) {\n\t\tmpp_err",
            "\tif (!np || !of_device_is_available(np)) {\n\t\tof_node_put(np);\n\t\tmpp_err",
        ],
    ]
)
REPLACEMENTS["mpp_service.c"].extend(
    [['\t\t.name = "mpp_service",', '\t\t.name = "mpp_service",\n\t\t.suppress_bind_attrs = true,']]
)

REPLACEMENTS["mpp_service.c"].extend(
    [
        [
            "\tmpp_init_grf(srv->dev->of_node,\n\t\t     &srv->grf_infos[type],\n\t\t     grf_name);",
            "\tret = mpp_init_grf(srv->dev->of_node,\n\t\t     &srv->grf_infos[type],\n\t\t     grf_name);\n\tif (ret)\n\t\treturn ret;",
        ],
        [
            '\t\tmpp_add_driver(srv, MPP_DRIVER_##X, &rockchip_##x##_driver, "grf_"#x);\\',
            '\t\tif ((ret = mpp_add_driver(srv, MPP_DRIVER_##X, &rockchip_##x##_driver, "grf_"#x)))\\\n\t\t\tgoto fail_drivers;\\',
        ],
        [
            "\nfail_register:\n",
            "\nfail_drivers:\n\tfor (i = 0; i < MPP_DRIVER_BUTT; i++)\n\t\tmpp_remove_driver(srv, i);\n\tmpp_procfs_remove(srv);\n\tmpp_remove_service(srv);\nfail_register:\n",
        ],
    ]
)


REPLACEMENTS["mpp_vepu2.c"].extend(
    [
        [
            "\t\t.name = VEPU2_DRIVER_NAME,",
            "\t\t.name = VEPU2_DRIVER_NAME,\n\t\t.suppress_bind_attrs = true,",
        ],
        [
            "\tmpp_clk_safe_enable(enc->aclk_info.clk);\n\tmpp_clk_safe_enable(enc->hclk_info.clk);\n\n\treturn 0;",
            "\tint ret;\n\n\tif (IS_ERR_OR_NULL(enc->aclk_info.clk) || IS_ERR_OR_NULL(enc->hclk_info.clk))\n\t\treturn -ENODEV;\n\tret = clk_prepare_enable(enc->aclk_info.clk);\n\tif (ret)\n\t\treturn ret;\n\tret = clk_prepare_enable(enc->hclk_info.clk);\n\tif (ret)\n\t\tclk_disable_unprepare(enc->aclk_info.clk);\n\treturn ret;",
        ],
        [
            "\tmpp_write(mpp, VEPU2_REG_ENC_EN, 0);\n\tudelay(5);\n\tif (enc->rst_a && enc->rst_h) {",
            "\tif (IS_ERR_OR_NULL(enc->rst_a) || IS_ERR_OR_NULL(enc->rst_h))\n\t\treturn -ENODEV;\n\tmpp_write(mpp, VEPU2_REG_ENC_EN, 0);\n\tudelay(5);\n\tif (enc->rst_a && enc->rst_h) {",
        ],
    ]
)
REPLACEMENTS["mpp_common.c"].extend(
    [
        [
            "\tpm_stay_awake(mpp->dev);\n\n\tif (mpp->hw_ops->clk_on)\n\t\tmpp->hw_ops->clk_on(mpp);\n\n\treturn 0;",
            "\tpm_stay_awake(mpp->dev);\n\n\tif (mpp->hw_ops->clk_on) {\n\t\tret = mpp->hw_ops->clk_on(mpp);\n\t\tif (ret) {\n\t\t\tpm_relax(mpp->dev);\n\t\t\tpm_runtime_put_sync_suspend(mpp->dev);\n\t\t\treturn ret;\n\t\t}\n\t}\n\treturn 0;",
        ]
    ]
)


REPLACEMENTS["mpp_iommu.c"].extend(
    [
        [
            "\tmutex_unlock(&dma->list_mutex);\n\n\tdmabuf = dma_buf_get(fd);",
            "\n\tdmabuf = dma_buf_get(fd);",
        ],
        [
            '\t\tmpp_err("dma_buf_get fd %d failed(%d)\\n", fd, ret);\n\t\treturn ERR_PTR(ret);',
            '\t\tmpp_err("dma_buf_get fd %d failed(%d)\\n", fd, ret);\n\t\tmutex_unlock(&dma->list_mutex);\n\t\treturn ERR_PTR(ret);',
        ],
        [
            "\t/* A new DMA buffer */\n\tmutex_lock(&dma->list_mutex);",
            "\t/* Keep lookup, mapping and publication serialized. */",
        ],
        [
            "\tlist_del_init(&buffer->link);\n\tmutex_unlock(&dma->list_mutex);\n\n\tbuffer->dmabuf = dmabuf;",
            "\tlist_del_init(&buffer->link);\n\n\tbuffer->dmabuf = dmabuf;",
        ],
        ["\tmutex_lock(&dma->list_mutex);\n\tdma->buffer_count++;", "\tdma->buffer_count++;"],
        [
            "fail_attach:\n\tbuffer->dmabuf = NULL;\n\tmutex_lock(&dma->list_mutex);",
            "fail_attach:\n\tbuffer->dmabuf = NULL;",
        ],
    ]
)


REPLACEMENTS["mpp_common.c"].extend(
    [
        ["\tif (task->mem_count > mem_num) {", "\tif (task->mem_count >= mem_num) {"],
        [
            "const struct file_operations rockchip_mpp_fops = {\n",
            "\nconst struct file_operations rockchip_mpp_fops = {\n\t.owner\t\t= THIS_MODULE,\n",
        ],
        [
            "static int mpp_dev_open(struct inode *inode, struct file *filp)\n{\n\tstruct mpp_session *session = NULL;\n\tstruct mpp_service *srv = container_of(inode->i_cdev,\n\t\t\t\t\t       struct mpp_service,\n\t\t\t\t\t       mpp_cdev);\n\tmpp_debug_enter();\n\n\tsession = mpp_session_init();\n\tif (!session)\n\t\treturn -ENOMEM;\n\n\tsession->srv = srv;\n\n\tif (session->srv) {\n\t\tmutex_lock(&srv->session_lock);\n\t\tlist_add_tail(&session->service_link, &srv->session_list);\n\t\tmutex_unlock(&srv->session_lock);\n\t}\n\tsession->process_task = mpp_process_task_default;\n\tsession->wait_result = mpp_wait_result_default;\n\tsession->deinit = mpp_session_deinit_default;\n\tfilp->private_data = (void *)session;\n\n\tmpp_debug_leave();\n\n\treturn nonseekable_open(inode, filp);\n}\n",
            "static int mpp_dev_open(struct inode *inode, struct file *filp)\n{\n\t/* Probe-only build: no userspace DMA or task submission. */\n\treturn -EOPNOTSUPP;\n}\n",
        ],
    ]
)


REPLACEMENTS["mpp_common.c"].extend(
    [
        [
            '\t\tdev_err(dev, "failed to attach iommu\\n");\n\t\tmpp->iommu_info = NULL;',
            '\t\tdev_err(dev, "failed to attach iommu\\n");\n\t\tret = PTR_ERR(mpp->iommu_info);\n\t\tmpp->iommu_info = NULL;\n\t\tgoto failed;',
        ],
        [
            "\t\tif (mpp->hw_ops->clk_on)\n\t\t\tmpp->hw_ops->clk_on(mpp);\n\n\t\thw_info->hw_id",
            "\t\tif (mpp->hw_ops->clk_on) {\n\t\t\tret = mpp->hw_ops->clk_on(mpp);\n\t\t\tif (ret) {\n\t\t\t\tpm_runtime_put_sync(dev);\n\t\t\t\tif (mpp->hw_ops->exit)\n\t\t\t\t\tmpp->hw_ops->exit(mpp);\n\t\t\t\tgoto failed;\n\t\t\t}\n\t\t}\n\n\t\thw_info->hw_id",
        ],
        [
            "static struct mpp_session *mpp_session_init(void)",
            "static __maybe_unused struct mpp_session *mpp_session_init(void)",
        ],
        [
            "static void mpp_session_deinit_default(",
            "static __maybe_unused void mpp_session_deinit_default(",
        ],
        [
            "static int mpp_process_task_default(",
            "static __maybe_unused int mpp_process_task_default(",
        ],
        [
            "static int mpp_wait_result_default(",
            "static __maybe_unused int mpp_wait_result_default(",
        ],
    ]
)
REPLACEMENTS["mpp_vepu2.c"].extend(
    [
        [
            '\t\tdev_err(dev, "register interrupter runtime failed\\n");\n\t\treturn -EINVAL;\n\t}\n\n\tmpp->fault_handler = vepu2_iommu_fault_handle;\n\tmpp->session_max_buffers = VEPU2_SESSION_MAX_BUFFERS;\n\tvepu_procfs_init(mpp);\n\t/* register current device to mpp service */',
            '\t\tdev_err(dev, "register interrupter runtime failed\\n");\n\t\tmpp_dev_remove(mpp);\n\t\treturn ret;\n\t}\n\n\tmpp->fault_handler = vepu2_iommu_fault_handle;\n\tmpp->session_max_buffers = VEPU2_SESSION_MAX_BUFFERS;\n\tvepu_procfs_init(mpp);\n\t/* register current device to mpp service */',
        ]
    ]
)


REPLACEMENTS["mpp_common.c"].extend(
    [
        [
            "\tu32 timing_en = mpp->srv->timing_en;\n\n\tif (task && timing_en) {",
            "\tu32 timing_en = mpp->srv->timing_en;\n\n\t/* An idle shared IRQ must not touch powered-down registers. */\n\tif (!task)\n\t\treturn IRQ_NONE;\n\n\tif (task && timing_en) {",
        ]
    ]
)


REPLACEMENTS["mpp_vepu2.c"].extend(
    [
        [
            '\tret = mpp_dev_probe(mpp, pdev);\n\tif (ret) {\n\t\tdev_err(dev, "probe sub driver failed\\n");\n\t\treturn -EINVAL;\n\t}\n\n\tret = devm_request_threaded_irq(dev, mpp->irq,\n\t\t\t\t\tmpp_dev_irq,\n\t\t\t\t\tNULL,\n\t\t\t\t\tIRQF_SHARED,\n\t\t\t\t\tdev_name(dev), mpp);\n\tif (ret) {\n\t\tdev_err(dev, "register interrupter runtime failed\\n");\n\t\tmpp_dev_remove(mpp);\n\t\treturn ret;\n\t}\n\n\tmpp->fault_handler = vepu2_iommu_fault_handle;\n\tmpp->session_max_buffers = VEPU2_SESSION_MAX_BUFFERS;\n\tvepu_procfs_init(mpp);\n\t/* register current device to mpp service */\n\tmpp_dev_register_srv(mpp, mpp->srv);\n',
            '\tif (!mpp->var)\n\t\treturn -ENODEV;\n\n\tret = mpp_dev_probe(mpp, pdev);\n\tif (ret) {\n\t\tdev_err(dev, "probe sub driver failed\\n");\n\t\treturn ret;\n\t}\n\n\t/* Probe-only: no IRQ, fault callback, procfs or task publication. */\n\tdev_info(dev, "probe-only hardware id %#x\\n", mpp->var->hw_info->hw_id);\n',
        ],
        [
            "\t\t/* Unregister this shared IRQ handler and wait for completion. */\n\t\tdevm_free_irq(dev, mpp->irq, mpp);\n\t\tmpp_dev_remove(mpp);\n\t\tvepu_procfs_remove(mpp);",
            "\t\t/* Probe-only path has no IRQ or procfs registration. */\n\t\tmpp_dev_remove(mpp);",
        ],
        [
            '\tif (strstr(np->name, "ccu"))\n\t\tret = vepu_ccu_probe(pdev);\n\telse if (strstr(np->name, "core"))\n\t\tret = vepu_core_probe(pdev);\n\telse\n\t\tret = vepu_probe_default(pdev);',
            '\tif (strstr(np->name, "ccu") || strstr(np->name, "core"))\n\t\treturn -EOPNOTSUPP;\n\tret = vepu_probe_default(pdev);',
        ],
        ["static int vepu_ccu_probe(", "static int __maybe_unused vepu_ccu_probe("],
        ["static int vepu_core_probe(", "static int __maybe_unused vepu_core_probe("],
    ]
)


REPLACEMENTS["mpp_common.c"].extend(
    [
        [
            "static int mpp_attach_service(struct mpp_dev *mpp, struct device *dev)\n{",
            "static void mpp_detach_workqueue(struct mpp_dev *mpp);\n\nstatic int mpp_attach_service(struct mpp_dev *mpp, struct device *dev)\n{",
        ],
        [
            '\tif (!np || !of_device_is_available(np)) {\n\t\tdev_err(dev, "failed to get the mpp service node\\n");',
            '\tif (!np || !of_device_is_available(np)) {\n\t\tof_node_put(np);\n\t\tdev_err(dev, "failed to get the mpp service node\\n");',
        ],
        [
            "\tmpp_attach_workqueue(mpp, queue);\n\n\tret = of_property_read_u32",
            "\tmpp_attach_workqueue(mpp, queue);\n\tif (!mpp->queue)\n\t\treturn -EINVAL;\n\n\tret = of_property_read_u32",
        ],
        [
            "\t\t\t\treset_group_node, mpp->srv->reset_group_cnt);\n\t\t\treturn -ENODEV;",
            "\t\t\t\treset_group_node, mpp->srv->reset_group_cnt);\n\t\t\tmpp_detach_workqueue(mpp);\n\t\t\treturn -ENODEV;",
        ],
        [
            "\t\tpm_runtime_put_sync(dev);\n\t}\n\n\treturn ret;\nfailed:",
            "\t\tret = pm_runtime_put_sync_suspend(dev);\n\t\tif (ret < 0) {\n\t\t\tif (mpp->hw_ops->exit)\n\t\t\t\tmpp->hw_ops->exit(mpp);\n\t\t\tgoto failed;\n\t\t}\n\t}\n\n\treturn 0;\nfailed:",
        ],
    ]
)


REPLACEMENTS["mpp_common.c"].extend(
    [
        [
            "int mpp_dev_remove(struct mpp_dev *mpp)\n{\n\tif (mpp->hw_ops->exit)\n\t\tmpp->hw_ops->exit(mpp);\n\n\tmpp_iommu_remove(mpp->iommu_info);\n\tmpp_detach_workqueue(mpp);\n\tdevice_init_wakeup(mpp->dev, false);\n\tpm_runtime_disable(mpp->dev);\n\n\treturn 0;\n}",
            'int mpp_dev_remove(struct mpp_dev *mpp)\n{\n\tstruct device *dev = mpp->dev;\n\n\tdev_info(dev, "teardown: hardware exit begin\\n");\n\tif (mpp->hw_ops->exit)\n\t\tmpp->hw_ops->exit(mpp);\n\tdev_info(dev, "teardown: hardware exit complete\\n");\n\n\tdev_info(dev, "teardown: IOMMU reference release begin\\n");\n\tmpp_iommu_remove(mpp->iommu_info);\n\tmpp->iommu_info = NULL;\n\tdev_info(dev, "teardown: IOMMU reference release complete\\n");\n\tdev_info(dev, "teardown: queue detach begin\\n");\n\tmpp_detach_workqueue(mpp);\n\tdev_info(dev, "teardown: queue detach complete\\n");\n\tdev_info(dev, "teardown: runtime PM barrier begin\\n");\n\tpm_runtime_barrier(dev);\n\tpm_runtime_dont_use_autosuspend(dev);\n\tpm_runtime_disable(dev);\n\tdev_info(dev, "teardown: runtime PM disabled\\n");\n\tdevice_init_wakeup(dev, false);\n\tdev_info(dev, "teardown: complete\\n");\n\n\treturn 0;\n}',
        ]
    ]
)


REPLACEMENTS["mpp_service.c"].extend(
    [
        [
            'static void mpp_service_remove(struct platform_device *pdev)\n{\n\tstruct mpp_taskqueue *queue;\n\tstruct device *dev = &pdev->dev;\n\tstruct mpp_service *srv = platform_get_drvdata(pdev);\n\tint i;\n\n\tdev_info(dev, "remove device\\n");\n\tatomic_inc(&srv->shutdown_request);\n\n\tfor (i = 0; i < srv->taskqueue_cnt; i++) {\n\t\tqueue = srv->task_queues[i];\n\t\tif (queue && queue->kworker_task) {\n\t\t\t/* Keep the worker alive while IRQ/timeout completion drains tasks. */\n\t\t\tfor (;;) {\n\t\t\t\tbool pending, running;\n\t\t\t\tunsigned long flags;\n\n\t\t\t\tkthread_flush_worker(&queue->worker);\n\t\t\t\tmutex_lock(&queue->pending_lock);\n\t\t\t\tpending = !list_empty(&queue->pending_list);\n\t\t\t\tspin_lock_irqsave(&queue->running_lock, flags);\n\t\t\t\trunning = !list_empty(&queue->running_list);\n\t\t\t\tspin_unlock_irqrestore(&queue->running_lock, flags);\n\t\t\t\tmutex_unlock(&queue->pending_lock);\n\t\t\t\tif (!pending && !running)\n\t\t\t\t\tbreak;\n\t\t\t\tmsleep(20);\n\t\t\t}\n\t\t\tkthread_stop(queue->kworker_task);\n\t\t\tqueue->kworker_task = NULL;\n\t\t}\n\t}\n\n\t/* remove sub drivers */\n\tfor (i = 0; i < MPP_DRIVER_BUTT; i++)\n\t\tmpp_remove_driver(srv, i);\n\n\tmpp_remove_service(srv);\n\tclass_destroy(srv->cls);\n\tmpp_procfs_remove(srv);\n\n\treturn;\n}',
            'static void mpp_service_remove(struct platform_device *pdev)\n{\n\tstruct mpp_taskqueue *queue;\n\tstruct device *dev = &pdev->dev;\n\tstruct mpp_service *srv = platform_get_drvdata(pdev);\n\tint i;\n\n\tdev_info(dev, "remove device\\n");\n\tatomic_inc(&srv->shutdown_request);\n\n\tfor (i = 0; i < srv->taskqueue_cnt; i++) {\n\t\tqueue = srv->task_queues[i];\n\t\tif (queue && queue->kworker_task) {\n\t\t\t/* Keep the worker alive while IRQ/timeout completion drains tasks. */\n\t\t\tfor (;;) {\n\t\t\t\tbool pending, running;\n\t\t\t\tunsigned long flags;\n\n\t\t\t\tkthread_flush_worker(&queue->worker);\n\t\t\t\tmutex_lock(&queue->pending_lock);\n\t\t\t\tpending = !list_empty(&queue->pending_list);\n\t\t\t\tspin_lock_irqsave(&queue->running_lock, flags);\n\t\t\t\trunning = !list_empty(&queue->running_list);\n\t\t\t\tspin_unlock_irqrestore(&queue->running_lock, flags);\n\t\t\t\tmutex_unlock(&queue->pending_lock);\n\t\t\t\tif (!pending && !running)\n\t\t\t\t\tbreak;\n\t\t\t\tmsleep(20);\n\t\t\t}\n\t\t\tdev_info(dev, "teardown: queue %d drained\\n", i);\n\t\t}\n\t}\n\n\t/* Keep workers alive until hardware drivers have detached. */\n\tfor (i = 0; i < MPP_DRIVER_BUTT; i++) {\n\t\tdev_info(dev, "teardown: subdriver %d unregister begin\\n", i);\n\t\tmpp_remove_driver(srv, i);\n\t\tdev_info(dev, "teardown: subdriver %d unregister complete\\n", i);\n\t}\n\tfor (i = 0; i < srv->taskqueue_cnt; i++) {\n\t\tqueue = srv->task_queues[i];\n\t\tif (queue && queue->kworker_task) {\n\t\t\tdev_info(dev, "teardown: worker %d stop begin\\n", i);\n\t\t\tkthread_stop(queue->kworker_task);\n\t\t\tqueue->kworker_task = NULL;\n\t\t\tdev_info(dev, "teardown: worker %d stop complete\\n", i);\n\t\t}\n\t}\n\n\tdev_info(dev, "teardown: service resources begin\\n");\n\tmpp_remove_service(srv);\n\tclass_destroy(srv->cls);\n\tmpp_procfs_remove(srv);\n\tdev_info(dev, "teardown: service complete\\n");\n\n\treturn;\n}',
        ]
    ]
)


REPLACEMENTS["mpp_service.c"].extend(
    [
        [
            "static int mpp_remove_driver(struct mpp_service *srv, int i)\n{\n\tif (srv && srv->sub_drivers[i]) {\n\t\tmpp_set_grf(&srv->grf_infos[i]);\n\t\tplatform_driver_unregister(srv->sub_drivers[i]);\n\t\tsrv->sub_drivers[i] = NULL;\n\t}\n\n\treturn 0;\n}",
            'static int mpp_remove_driver(struct mpp_service *srv, int i)\n{\n\tif (srv && srv->sub_drivers[i]) {\n\t\t/* VEPU2 is probe-only: no task routing needs restoration. */\n\t\tif (i != MPP_DRIVER_VEPU2)\n\t\t\tmpp_set_grf(&srv->grf_infos[i]);\n\t\tdev_info(srv->dev, "teardown: platform driver %d (%s) unregister begin\\n",\n\t\t\t i, srv->sub_drivers[i]->driver.name);\n\t\tplatform_driver_unregister(srv->sub_drivers[i]);\n\t\tdev_info(srv->dev, "teardown: platform driver %d unregister complete\\n", i);\n\t\tsrv->sub_drivers[i] = NULL;\n\t}\n\n\treturn 0;\n}',
        ]
    ]
)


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
