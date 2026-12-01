/* SPDX-License-Identifier: GPL-2.0 */
/* KSU4K: selinux_hide 依赖 policy 备份与 _with_policy API，4.x 不提供，置空。 */
#include <linux/version.h>

#if LINUX_VERSION_CODE < KERNEL_VERSION(5, 0, 0)
#include "klog.h" // IWYU pragma: keep
#include "feature/selinux_hide.h"

void ksu_selinux_hide_init(void)
{
	pr_info("KSU4K: 4.x 无 selinux_hide（T3 档）\n");
}
void ksu_selinux_hide_exit(void) {}
void ksu_selinux_hide_drop_backup_if_unused(void) {}
void ksu_selinux_hide_handle_second_stage(void) {}
void ksu_selinux_hide_handle_post_fs_data(void) {}
#endif
