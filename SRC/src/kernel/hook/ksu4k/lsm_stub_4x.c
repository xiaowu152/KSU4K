/* SPDX-License-Identifier: GPL-2.0 */
/*
 * KSU4K: 4.x 后端 —— LSM hook 兼容桩
 *
 * 为什么 4.x 不能直接用上游的 hook/lsm_hook.c：
 *   4.14 的 LSM 结构和 5.x 完全不同（已对照 linux-4.14.336 源码确认）：
 *
 *     4.14  struct security_hook_list { struct list_head list; struct list_head *head;
 *                                       union security_list_options hook; char *lsm; }
 *           struct security_hook_heads { struct list_head capget; ... }   // 双向链表，成员名 capget
 *
 *     5.x   struct security_hook_list { struct hlist_node list; union ... hook; ... }
 *           struct security_hook_heads { struct hlist_head cap_capget; ... } // hlist，成员名 cap_capget
 *
 *   上游新代码用 hlist_for_each_entry + head->first 插入，在 4.14 上连编译都过不了。
 *   而 4.x 其实不需要这套运行时 patch：CONFIG_KSU=y（编进内核）时，
 *   v0.9.5 的做法是 security_add_hooks() 正规注册，安全且简单：
 *     static struct security_hook_list ksu_hooks[] = { LSM_HOOK_INIT(...) };
 *     security_add_hooks(ksu_hooks, ARRAY_SIZE(ksu_hooks), "ksu");
 *
 * 上游最新版把这条路径删了，只保留 LKM 运行时 patch。所以 4.x 上：
 *   - selinux_hide 这类依赖 ksu_lsm_hook() 的功能无法提供 -> 返回 -EOPNOTSUPP
 *   - 核心 su 路径不受影响（它走 syscall table patch，不是 LSM）
 *
 * 后续若要补 4.x 的 LSM 能力，应新增一个 security_add_hooks 版本的
 * lsm_hook_4x.c（静态 hook 数组），而不是在这份 stub 上加逻辑。
 */

#include <linux/types.h>
#include <linux/printk.h>
#include <linux/errno.h>

#include "klog.h" // IWYU pragma: keep
#include "hook/lsm_hook.h"

void ksu_lsm_hook_init(void)
{
	pr_info("ksu4k: lsm_hook 4.x stub 已加载（运行时 LSM patch 不可用，"
		"核心 su 路径不依赖它）\n");
}

void ksu_lsm_hook_exit(void)
{
	/* 没有任何 hook 被安装，无需恢复 */
}

int ksu_lsm_hook(struct ksu_lsm_hook *hook)
{
	(void)hook;
	return -EOPNOTSUPP;
}

void ksu_lsm_unhook(struct ksu_lsm_hook *hook)
{
	(void)hook;
}

int ksu_register_lsm_hook(struct ksu_lsm_hook *hook)
{
	(void)hook;
	return -EOPNOTSUPP;
}

void ksu_unregister_lsm_hook(struct ksu_lsm_hook *hook)
{
	(void)hook;
}
