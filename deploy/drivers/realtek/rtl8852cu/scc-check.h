/* Included at the end of the copied cfg80211 translation unit only. */
#ifndef CONFIG_CONCURRENT_MODE
#error "Expected concurrent wireless roles"
#endif
#if !defined(CONFIG_IFACE_NUMBER) || CONFIG_IFACE_NUMBER != 2
#error "Expected exactly two interfaces"
#endif
#if defined(CONFIG_DBCC_SUPPORT) || defined(CONFIG_MCC_MODE)
#error "This experiment permits only single-channel concurrency"
#endif
#include <linux/module.h>
MODULE_INFO(networkforge_trial, "scc2");
