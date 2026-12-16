"""Harden experimental MPP service initialization before compilation."""

import sys
from pathlib import Path


def main() -> None:
    """Apply checked replacements to the captured vendor source."""
    path = Path(sys.argv[1]) / "drivers/video/rockchip/mpp/mpp_service.c"
    source = path.read_text()
    replacements = [
        (
            "module_platform_driver(mpp_service_driver);",
            'static bool enable;\nmodule_param(enable, bool, 0444);\nMODULE_PARM_DESC(enable, "Explicitly enable experimental MPP driver registration");\n\nstatic int __init mpp_service_init(void)\n{\n\tif (!enable)\n\t\treturn -ENODEV;\n\treturn platform_driver_register(&mpp_service_driver);\n}\n\nstatic void __exit mpp_service_exit(void)\n{\n\tplatform_driver_unregister(&mpp_service_driver);\n}\n\nmodule_init(mpp_service_init);\nmodule_exit(mpp_service_exit);',
        ),
        (
            'NULL, "%s", service_name);\n\n\treturn 0;',
            'NULL, "%s", service_name);\n\tif (IS_ERR(srv->child_dev)) {\n\t\tret = PTR_ERR(srv->child_dev);\n\t\tcdev_del(&srv->mpp_cdev);\n\t\tunregister_chrdev_region(srv->dev_id, 1);\n\t\treturn ret;\n\t}\n\n\treturn 0;',
        ),
        (
            "srv->taskqueue_cnt, MPP_DEVICE_BUTT);\n\t\treturn -EINVAL;",
            "srv->taskqueue_cnt, MPP_DEVICE_BUTT);\n\t\tret = -EINVAL;\n\t\tgoto fail_register;",
        ),
        (
            "queue = mpp_taskqueue_init(dev);\n\t\tif (!queue)\n\t\t\tcontinue;",
            "queue = mpp_taskqueue_init(dev);\n\t\tif (!queue) {\n\t\t\tret = -ENOMEM;\n\t\t\tgoto fail_register;\n\t\t}",
        ),
        (
            "srv->task_queues[i] = queue;",
            "if (IS_ERR(queue->kworker_task)) {\n\t\t\tret = PTR_ERR(queue->kworker_task);\n\t\t\tgoto fail_register;\n\t\t}\n\t\tsrv->task_queues[i] = queue;",
        ),
        (
            "srv->reset_group_cnt, MPP_DEVICE_BUTT);\n\t\treturn -EINVAL;",
            "srv->reset_group_cnt, MPP_DEVICE_BUTT);\n\t\tret = -EINVAL;\n\t\tgoto fail_register;",
        ),
        (
            "if (!group)\n\t\t\t\tcontinue;",
            "if (!group) {\n\t\t\t\tret = -ENOMEM;\n\t\t\t\tgoto fail_register;\n\t\t\t}",
        ),
        (
            "ret = mpp_register_service(srv, MPP_SERVICE_NAME);",
            "mutex_init(&srv->session_lock);\n\tINIT_LIST_HEAD(&srv->session_list);\n\tret = mpp_register_service(srv, MPP_SERVICE_NAME);",
        ),
        (
            "\tmutex_init(&srv->session_lock);\n\tINIT_LIST_HEAD(&srv->session_list);\n\tmpp_procfs_init(srv);",
            "\tmpp_procfs_init(srv);",
        ),
        (
            "fail_register:\n\tclass_destroy(srv->cls);",
            "fail_register:\n\tfor (i = 0; i < ARRAY_SIZE(srv->task_queues); i++) {\n\t\tqueue = srv->task_queues[i];\n\t\tif (queue && queue->kworker_task) {\n\t\t\tkthread_stop(queue->kworker_task);\n\t\t\tqueue->kworker_task = NULL;\n\t\t}\n\t}\n\tclass_destroy(srv->cls);",
        ),
    ]
    for old, new in replacements:
        if source.count(old) != 1:
            raise SystemExit("Unexpected MPP service source: " + old)
        source = source.replace(old, new)
    path.write_text(source)


if __name__ == "__main__":
    main()
