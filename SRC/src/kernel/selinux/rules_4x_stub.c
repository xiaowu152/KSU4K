/* SPDX-License-Identifier: GPL-2.0 */
/*
 * KSU4K: 4.x 的 SELinux policy 改写后端。
 *
 * 上游 selinux/rules.c + sepolicy.c 依赖 5.x 才成形的一整套内部结构：
 *   - struct selinux_policy（5.4 才把 selinux_ss 挪成 selinux_policy）
 *   - policydb.avtab 的数组实现（4.x 是 flex_array）
 *   - filename_trans_key / filename_trans_datum 的新布局（5.7 重写）
 *   - security_context_to_sid_with_policy() 等 _with_policy 族 API
 * 这些在 4.x 上不是缺一个函数，而是整套数据结构被重写过，无法用 shim 抹平。
 *
 * 因此 T3 档（4.x）关闭 policy 注入：root 授予、su 提权、ksud 启动全部照常，
 * 只有「把 kernelsu 自己的规则写进 SELinux policy」这一步跳过。
 */
#include <linux/version.h>

#if LINUX_VERSION_CODE < KERNEL_VERSION(5, 0, 0)
#include "klog.h" // IWYU pragma: keep
#include "selinux/selinux.h"

int handle_sepolicy(void __user *user_data, u64 data_len)
{
	(void)user_data;
	(void)data_len;
	return -EOPNOTSUPP;
}

void apply_kernelsu_rules(void)
{
	pr_info("KSU4K: 4.x 跳过 SELinux policy 注入（T3 档）\n");
}
#endif
