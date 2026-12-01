/* SPDX-License-Identifier: GPL-2.0 */
/*
 * KSU4K: 4.x 后端 —— 内核只读内存改写
 *
 * 上游最新版的 hook/arm64/patch_memory.c 依赖一批 5.x API，在 4.x 上编不过：
 *   - copy_to_kernel_nofault      (4.14 无，叫 probe_kernel_write；5.8 才改名)
 *   - p4d_offset / p4d_leaf       (4.14 arm64 无 p4d 层级)
 *   - pmd_leaf / pud_leaf         (5.x 引入，4.x 是 pmd_trans_huge 等)
 *   - dcache_clean_inval_poc      (5.14 才引入)
 * 所以 4.x 不能沿用它的 fixmap 方案。
 *
 * 这里改用 v0.9.5 在 4.4~4.19 上验证过的方案：
 *   phys_to_page/virt_to_page -> vmap 建一个可写别名 -> memcpy -> vunmap
 * 优点是对 4.x 全版本通用（4.11 前后的 __ro_after_init 都能绕过），
 * 不需要页表遍历，也不依赖 text-patching 框架。
 *
 * 适用范围：内核镜像 / 线性映射区内的只读数据
 *   - sys_call_table[]
 *   - security_hook_heads（4.11+ 的 __lsm_ro_after_init）
 * 这是 KSU 在 4.x 上实际会改的全部目标，都在线性映射区。
 */

#include <linux/mm.h>
#include <linux/vmalloc.h>
#include <linux/types.h>
#include <linux/printk.h>
#include <linux/version.h>
#include <asm/cacheflush.h>

#include "klog.h" // IWYU pragma: keep
#include "../patch_memory.h"

#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 0, 0)
#error "patch_memory_4x.c 只用于 4.x；5.x 请用上游 hook/arm64/patch_memory.c"
#endif

/* 4.x 上 __flush_dcache_area 是 arm64 专有；x86 走 clflush 路径由内核处理 */
static inline void ksu4k_flush_dcache(void *addr, size_t len)
{
#ifdef __aarch64__
	__flush_dcache_area(addr, len);
#else
	(void)addr;
	(void)len;
#endif
}

/*
 * 物理地址换算：4.x 的线性映射区直接用 __pa 即可。
 * 4.x 没有 p4d 层级，也无需处理 huge page —— 上游的页表遍历在 4.x 上
 * 既编不过也没必要（我们只改内核镜像里的普通 4K 映射页）。
 */
unsigned long phys_from_virt(unsigned long addr, int *err)
{
	if (err)
		*err = 0;
	return __pa(addr);
}

int ksu_patch_text(void *dst, void *src, size_t len, int flags)
{
	unsigned long addr = (unsigned long)dst;
	unsigned long base = addr & PAGE_MASK;
	unsigned long offset = addr & ~PAGE_MASK;
	struct page *page;
	void *map;

	if (!dst || !src || !len)
		return -EINVAL;
	if (offset + len > PAGE_SIZE) {
		pr_err("ksu4k: patch crosses page boundary (off=0x%lx len=%zu)\n",
		       offset, len);
		return -EINVAL;
	}

	page = virt_to_page((void *)base);
	if (!page)
		return -EFAULT;

	map = vmap(&page, 1, VM_MAP, PAGE_KERNEL);
	if (!map)
		return -ENOMEM;

	local_irq_disable();
	memcpy((char *)map + offset, src, len);
	local_irq_enable();
	vunmap(map);

	/*
	 * sys_call_table 是数据页，替换的是函数指针而不是指令本身：
	 * 只需要 dcache 一致性（ARM 上 I/D cache 分离但这里是数据）。
	 * 如果调用方明确要求 flush icache（比如真改指令），再走 icache。
	 */
	if (flags & KSU_PATCH_TEXT_FLUSH_DCACHE)
		ksu4k_flush_dcache(dst, len);
	if (flags & KSU_PATCH_TEXT_FLUSH_ICACHE)
		flush_icache_range(addr, addr + len);

	return 0;
}

/*
 * 扫描一段内核代码，找第一条跳转到 target 的 BL。
 * 纯 AArch64 指令编码判断，与内核版本无关，逻辑同上游。
 */
void *scan_call_to(void *start, size_t size, void *target)
{
#if defined(__aarch64__)
	const uint32_t *insn = (const uint32_t *)start;
	size_t count = size / sizeof(uint32_t);
	size_t i;

	for (i = 0; i < count; i++) {
		int32_t imm26;
		void *branch_target;

		/* BL: bits[31:26] == 0b100101 */
		if ((insn[i] & 0xFC000000U) != 0x94000000U)
			continue;

		imm26 = (int32_t)((insn[i] & 0x03FFFFFFU) << 6) >> 6;
		branch_target =
			(void *)((uintptr_t)&insn[i] + ((int64_t)imm26 << 2));

		if (branch_target == target)
			return (void *)&insn[i];
	}
#else
	(void)start;
	(void)size;
	(void)target;
#endif
	return NULL;
}
