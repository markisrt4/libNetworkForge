// SPDX-License-Identifier: GPL-2.0
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/of.h>
#include <linux/pm_runtime.h>

static unsigned int stage;
module_param(stage, uint, 0444);
MODULE_PARM_DESC(stage, "0=binding, 1=runtime PM, 2=autosuspend, 3=explicit resume/suspend");

static int forge_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	int ret;

	dev_info(dev, "forge: probe begin stage=%u\n", stage);
	if (stage == 0)
		return 0;
	if (stage == 2) {
		pm_runtime_set_autosuspend_delay(dev, 2000);
		pm_runtime_use_autosuspend(dev);
	}
	pm_runtime_enable(dev);
	dev_info(dev, "forge: runtime PM enabled\n");
	if (stage != 3)
		return 0;
	dev_info(dev, "forge: resume begin\n");
	ret = pm_runtime_resume_and_get(dev);
	dev_info(dev, "forge: resume result=%d\n", ret);
	if (ret < 0)
		goto fail;
	dev_info(dev, "forge: suspend begin\n");
	ret = pm_runtime_put_sync_suspend(dev);
	dev_info(dev, "forge: suspend result=%d\n", ret);
	if (ret < 0)
		goto fail;
	return 0;
fail:
	pm_runtime_disable(dev);
	return ret;
}

static void forge_remove(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;

	dev_info(dev, "forge: remove begin stage=%u\n", stage);
	if (stage) {
		pm_runtime_barrier(dev);
		if (stage == 2)
			pm_runtime_dont_use_autosuspend(dev);
		pm_runtime_disable(dev);
	}
	dev_info(dev, "forge: remove complete\n");
}

static const struct of_device_id forge_ids[] = {
	{ .compatible = "rockchip,vpu-encoder-v2" },
	{}
};
MODULE_DEVICE_TABLE(of, forge_ids);

static struct platform_driver forge_driver = {
	.probe = forge_probe,
	.remove_new = forge_remove,
	.driver = {
		.name = "forge_vepu_probe",
		.of_match_table = forge_ids,
		.suppress_bind_attrs = true,
	},
};

static int __init forge_init(void)
{
	int ret;

	if (stage > 3)
		return -EINVAL;
	pr_info("forge: registration begin stage=%u\n", stage);
	ret = platform_driver_register(&forge_driver);
	pr_info("forge: registration result=%d\n", ret);
	return ret;
}

static void __exit forge_exit(void)
{
	pr_info("forge: unregistration begin\n");
	platform_driver_unregister(&forge_driver);
	pr_info("forge: unregistration complete\n");
}
module_init(forge_init);
module_exit(forge_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Experimental VEPU2 lifecycle diagnostic; no DMA");
