# -*- coding: utf-8 -*-
"""boot.img -> ko：能提取就提取，不能提取就出一份编译配方（绝不假装能变出 ko）。"""

import os

from . import bootimg, compression, cpio
from .errors import KsuError, read_bytes
from .vermagic import kernel_version, read_ko_vermagic

RECIPE_README = """这个目录是给你编 ko 用的配方，不是 ko 本身。

为什么没有 ko：
  boot.img 里只有 header、Image、ramdisk。内核源码、Module.symvers、
  编译产物都不在里面。一个 .ko 是从源码编出来的，不存在"从 boot.img 反推出来"
  这回事 —— 谁说能，就是在骗你。

要拿到能加载的 ko，必须满足：
  1. 有目标机型的内核源码（版本号要和 boot.img 里的 %s 一致，包括 -g 后面的 commit 后缀）
  2. 内核 config 和现网一致（SMP / PREEMPT / MODVERSIONS 任何一个不同，vermagic 就不对）
  3. 开了 CONFIG_MODVERSIONS 的话，要用这台内核自己编出来的 Module.symvers
  4. 没开 CONFIG_MODULE_SIG_FORCE（开了就永远加载不了未签名模块，这条路直接死）

拿到 ko 之后，回到 lkm-patcher 注入：
  python3 lkm-patcher.py boot.img boot-lkm.img --ko ksu.ko --uname-r "%s"
"""

RECIPE_VERMAGIC = """# 目标 vermagic（编 ko 时必须逐字符对上）
# 第一部分来自镜像里内核的 Linux version 字符串，可信
version=%s
%s#
# 拿真值的最快办法（在目标机上跑）：
#   uname -r
#   zcat /proc/config.gz | grep -E 'CONFIG_(SMP|PREEMPT|MODULE_UNLOAD|MODVERSIONS|MODULE_SIG)'
# 或者直接看现成 ko：strings /path/to/any.ko | grep vermagic
"""

RECIPE_BUILD_SH = """#!/bin/sh
# 由 boot-to-ko.py 生成。它不会自己跑 —— 需要你来跑，因为内核源码不在这里。
#
# 用法：
#   KERNEL_SRC=/path/to/目标机型内核源码 \\
#   CROSS_COMPILE=aarch64-linux-gnu- \\
#   sh build.sh
#
# 目标 vermagic：%s

set -e
: "${KERNEL_SRC:?必须指定目标内核源码树}"
: "${CROSS_COMPILE:=aarch64-linux-gnu-}"
: "${KSU_SRC:=$(cd "$(dirname "$0")/.." && pwd)/KernelSU}"

echo "[1/2] 确认内核源码版本对不对"
grep -m1 '^VERSION\\|^PATCHLEVEL\\|^SUBLEVEL' "$KERNEL_SRC/Makefile"

echo "[2/2] 编 kernel 模块"
make -C "$KERNEL_SRC" \\
     M="$KSU_SRC/kernel" \\
     ARCH=arm64 \\
     CROSS_COMPILE="$CROSS_COMPILE" \\
     CONFIG_KSU=m \\
     modules

find "$KSU_SRC/kernel" -name '*.ko' -print
"""


def find_kos(entries):
    return [e for e in entries if e.name.endswith(".ko")]


def write_recipe(outdir, ver_info):
    os.makedirs(outdir, exist_ok=True)
    ver = ver_info[0] if ver_info else "<未知>"
    flags = ver_info[1] if ver_info else []

    flag_block = ""
    if flags:
        flag_block = ("# 下面这些只是从 Image 里扫到的线索，真正的取值以目标机内核的 CONFIG 为准\n"
                      "# 线索=%s\n" % " ".join(sorted(set(flags))))
    with open(os.path.join(outdir, "vermagic.txt"), "w", encoding="utf-8") as f:
        f.write(RECIPE_VERMAGIC % (ver, flag_block))

    build = os.path.join(outdir, "build.sh")
    with open(build, "w", encoding="utf-8") as f:
        f.write(RECIPE_BUILD_SH % ver)
    os.chmod(build, 0o755)

    with open(os.path.join(outdir, "README.txt"), "w", encoding="utf-8") as f:
        f.write(RECIPE_README % (ver, ver))


def run(boot, out, extract_only=False, recipe_only=False):
    """执行 boot-to-ko 的主流程，返回进程退出码。"""
    data = read_bytes(boot, "boot.img")
    hdr = bootimg.parse_header(data, allow_newer=True)
    kernel, ramdisk, _ = bootimg.slice_segments(data, hdr)
    if not ramdisk:
        raise KsuError("这个镜像没有 ramdisk 段，不是 Android boot.img？")

    print("boot.img       : v%d, page %d, ramdisk %d 字节"
          % (hdr.header_version, hdr.page_size, hdr.ramdisk_size))
    ver_info = kernel_version(kernel)
    if ver_info:
        print("内核版本       : %s%s" % (ver_info[0],
              ("  (线索: %s)" % " ".join(sorted(set(ver_info[1])))) if ver_info[1] else ""))
    else:
        print("内核版本       : 没在 Image 里找到 Linux version 字符串")

    kind = compression.detect(ramdisk)
    flat = compression.decompress(ramdisk, kind)
    entries, _ = cpio.parse(flat)
    kos = find_kos(entries)
    print("ramdisk 内 ko   : %d 个%s" % (
        len(kos), ("（" + ", ".join(e.name for e in kos) + "）") if kos else ""))

    os.makedirs(out, exist_ok=True)

    # --recipe：无论镜像里有没有 ko，都只出配方
    if recipe_only:
        rec = os.path.join(out, "build-recipe")
        write_recipe(rec, ver_info)
        print("\n已按 --recipe 生成编译配方（不提取镜像里的 ko）：")
        for f in ("vermagic.txt", "build.sh", "README.txt"):
            print("   %s/%s" % (rec, f))
        return 0

    if kos:
        mismatch = []
        for e in kos:
            base = os.path.basename(e.name)
            dst = os.path.join(out, base)
            with open(dst, "wb") as f:
                f.write(e.data)
            vm = read_ko_vermagic(e.data)
            print("  提取 %-20s -> %s (%d 字节)" % (base, dst, len(e.data)))
            print("       vermagic: %s" % (vm or "（没有 vermagic 字段，可能不是真 ko）"))
            if vm and ver_info:
                ko_ver = vm.split()[0]
                ok = ko_ver == ver_info[0]
                print("       与内核版本%s" % ("一致 ✓" if ok else "不一致 ✗（这个 ko 加载不进这台机器）"))
                if not ok:
                    print("       ko: %s / 内核: %s" % (ko_ver, ver_info[0]))
                    mismatch.append((base, ko_ver))
        if mismatch:
            print("\n注意：上面 %d 个 ko 和这台机器的内核版本对不上，注进去也加载不了。" % len(mismatch))
            print("     要么从别的镜像里找对的 ko，要么用 --recipe 出配方自己编。")
            return 3
        print("\n完成。注入回 boot.img：")
        print("   python3 lkm-patcher.py boot.img boot-lkm.img --ko %s/<上面那个>.ko" % out)
        return 0

    if extract_only:
        print("\nramdisk 里没有 .ko。--extract 只提取，不改配方。")
        return 1

    rec = os.path.join(out, "build-recipe")
    write_recipe(rec, ver_info)
    print("\nramdisk 里没有 ko，不能凭空变出来。已生成编译配方：")
    for f in ("vermagic.txt", "build.sh", "README.txt"):
        print("   %s/%s" % (rec, f))
    return 0