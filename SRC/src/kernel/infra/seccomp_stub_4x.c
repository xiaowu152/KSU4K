/* SPDX-License-Identifier: GPL-2.0 */
/*
 * KSU4K: 4.x 后端 —— seccomp 缓存兼容桩
 *
 * 上游 infra/seccomp_cache.c 直接操作 5.x 的 seccomp_filter 位图布局
 * （filter->bitmap / allow / cache 字段），4.14 的 struct seccomp_filter
 * 结构完全不同（无 bitmap 缓存机制）。
 *
 * 4.x 上这两个函数退化为空操作：功能影响是 setuid 后被 seccomp 限制的程序
 * 无法被"临时放行"某个 syscall（比如 reboot）。su 主体、模块挂载、
 * 大部分 App 不受影响。
 *
 * 需要完整功能时，正确做法是按 4.14 的 seccomp_filter 结构重写，而不是
 * 在这里硬塞逻辑 —— 我们没有真机回归条件，宁可保守。
 */

#include <linux/types.h>

#include "klog.h" // IWYU pragma: keep
#include "infra/seccomp_cache.h"

/* seccomp_cache.h 只用指针类型，但没带前向声明 */
struct seccomp_filter;

void ksu_seccomp_clear_cache(struct seccomp_filter *filter, int nr)
{
	(void)filter;
	(void)nr;
}

void ksu_seccomp_allow_cache(struct seccomp_filter *filter, int nr)
{
	(void)filter;
	(void)nr;
}
