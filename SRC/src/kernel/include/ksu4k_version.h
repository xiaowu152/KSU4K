/* SPDX-License-Identifier: GPL-2.0 */
/*
 * KSU4K: 4.x 版本守卫与兼容宏
 *
 * 由 kernel/Kbuild 通过 -include 强制包含到每个编译单元。
 * 所有 4.x 与 5.x 的差异判定都集中在这里，源文件里不要再散写
 * LINUX_VERSION_CODE 比较（上游已有的除外）。
 */

#ifndef __KSU4K_VERSION_H
#define __KSU4K_VERSION_H

#include <linux/version.h>

#define KSU4K_MIN_KERNEL KERNEL_VERSION(4, 4, 0)

#if LINUX_VERSION_CODE < KSU4K_MIN_KERNEL
#error "KSU4K: 仅支持 Linux 4.4 及以上内核"
#endif

#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 0, 0)
#error "KSU4K: 本树只面向 4.x；5.x+ 请直接用上游 tiann/KernelSU"
#endif

/* T1 = 4.14~4.19 主支持 / T2 = 4.9~4.13 / T3 = 4.4~4.8 实验 */
#if LINUX_VERSION_CODE >= KERNEL_VERSION(4, 14, 0)
#define KSU4K_TIER 1
#define KSU4K_TIER_NAME "T1(stable)"
#elif LINUX_VERSION_CODE >= KERNEL_VERSION(4, 9, 0)
#define KSU4K_TIER 2
#define KSU4K_TIER_NAME "T2(verify)"
#else
#define KSU4K_TIER 3
#define KSU4K_TIER_NAME "T3(experimental)"
#endif

/*
 * MODULE_IMPORT_NS 是 5.10 引入的（用于 LKM 跨命名空间引用符号）。
 * 4.x 没有模块命名空间，也不全是 LKM，这里定义为空。
 * 上游 core/init.c:262 直接用了它，4.x 上会 -Werror=implicit-int。
 */
#ifndef MODULE_IMPORT_NS
#define MODULE_IMPORT_NS(ns) /* no module namespaces on 4.x */
#endif

/*
 * untagged_addr 是 5.x 引入的（arm64 TBI / x86 LAM）。
 * 4.x 的用户地址不带 tag，恒等即可。
 */
#ifndef untagged_addr
#define untagged_addr(addr) ((unsigned long)(addr))
#endif

/*
 * __nocfi / fallthrough 在 4.19 都不存在。
 * 4.x 没有 CFI，__nocfi 为空即可；fallthrough 退化为空语句。
 */
#ifndef __nocfi
#define __nocfi
#endif

#ifndef fallthrough
#define fallthrough ((void)0)
#endif

/*
 * strncpy_from_user_nofault 的 4.x 替代。
 * 上游 feature/sucompat.c、runtime/ksud_integration.c、sulog/event.c
 * 直接调用了这个 5.3 才有的函数；4.14 的 maaccess.c 里只有
 * strncpy_from_unsafe_user，更早的版本连这个都没有。
 * 这里用 5.10 之前的 set_fs 方案兜底（与 v0.9.5 的实现一致）。
 */
#if LINUX_VERSION_CODE < KERNEL_VERSION(5, 3, 0)

#include <linux/uaccess.h>
#include <asm/uaccess.h>
#include <linux/mm.h> /* pagefault_disable 在 4.x 由 uaccess.h/mm.h 提供 */

static inline long ksu4k_strncpy_from_user_nofault(char *dst,
							   const void __user *unsafe_addr,
							   long count)
{
	mm_segment_t old_fs = get_fs();
	long ret;

	if (unlikely(count <= 0))
		return 0;

	set_fs(USER_DS);
	pagefault_disable();
	ret = strncpy_from_user(dst, unsafe_addr, count);
	pagefault_enable();
	set_fs(old_fs);

	if (ret >= count) {
		ret = count;
		dst[ret - 1] = '\0';
	} else if (ret > 0) {
		ret++;
	}

	return ret;
}

#define strncpy_from_user_nofault ksu4k_strncpy_from_user_nofault

#endif /* < 5.3 */


/* KSU4K: 4.x 的 task_work_add 第三参是 bool，没有 TWA_RESUME 枚举（5.9 才有） */
#ifndef TWA_RESUME
#define TWA_RESUME true
#endif
#ifndef TWA_NONE
#define TWA_NONE false
#endif

/* KSU4K: put_task_struct 在 4.x 于 linux/sched/task.h 声明 */
#include <linux/sched/task.h>


/* KSU4K: copy_{to,from}_user_nofault 是 5.8 才引入的。4.x 用 probe_kernel_read/write，
 * 它们在 4.x 对用户地址可用（x86/arm64 都不做内核地址限定）。 */
#if LINUX_VERSION_CODE < KERNEL_VERSION(5, 8, 0)
#include <linux/uaccess.h>
#ifndef copy_from_user_nofault
#define copy_from_user_nofault(dst, src, size) \
	probe_kernel_read((dst), (__force const void *)(src), (size))
#endif
#ifndef copy_to_user_nofault
#define copy_to_user_nofault(dst, src, size) \
	probe_kernel_write((__force void *)(dst), (src), (size))
#endif
#endif


/* KSU4K: task_pgrp()/task_session() 在 4.x 声明于 linux/sched/signal.h */
#include <linux/sched/signal.h>

#endif /* __KSU4K_VERSION_H */
