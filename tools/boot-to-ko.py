#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KSU4K · boot-to-ko.py

输入：一个 boot.img
输出：能加载到这台机器上的 ksu.ko —— 或者，如果做不到，输出「怎么做才能得到它」。

两种可能：

  A. ramdisk 里本来就有 ko
     直接从 cpio 里捞出来，落到 out/ 下，顺带读它的 vermagic，
     再和内核 Image 里 `Linux version` 对一遍。这是真的"输出 ko"。

  B. ramdisk 里没有 ko
     输出编译配方：目标 vermagic、内核版本串、一份 build.sh。
     不会假装能变出 ko —— 内核源码不在 boot.img 里，谁也变不出来。

用法：
  python3 boot-to-ko.py boot.img -o out/            自动判断（默认）
  python3 boot-to-ko.py boot.img -o out/ --extract  只提取，不给配方
  python3 boot-to-ko.py boot.img -o out/ --recipe   只出配方，不提取

支持 header v0 / v1 / v2（只读，不做重打包，所以没有 patcher 的 v0 限制）。
"""

import argparse
import importlib.util
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCHER = os.path.join(HERE, "lkm-patcher.py")


def _load_patcher():
    spec = importlib.util.spec_from_file_location("lkm_patcher", PATCHER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


try:
    LP = _load_patcher()
except Exception as e:  # pragma: no cover
    print("无法加载 lkm-patcher.py（需要它在同目录）：%s" % e, file=sys.stderr)
    sys.exit(2)


MAGIC = b"ANDROID!"
VERSIONS = {0: 1632, 1: 1648, 2: 1660}


def parse_header_any(data):
    """允许 v0/v1/v2 的只读解析。返回 dict。"""
    if len(data) < 1632:
        raise LP.PatcherError("文件太小，不是 boot image")
    if data[:8] != MAGIC:
        raise LP.PatcherError("魔数不对：前 8 字节不是 ANDROID!")
    (kernel_size, kernel_addr, ramdisk_size, ramdisk_addr,
     second_size, second_addr, tags_addr, page_size,
     header_version, os_version) = struct.unpack_from("<10I", data, 8)
    if header_version not in VERSIONS:
        raise LP.PatcherError("header_version=%d 不认识（支持 0/1/2）" % header_version)
    if page_size not in (2048, 4096, 8192, 16384):
        raise LP.PatcherError("page_size=%d 不像合法值" % page_size)
    return dict(kernel_size=kernel_size, ramdisk_size=ramdisk_size,
                page_size=page_size, header_version=header_version)


def segments(data, hdr):
    page = hdr["page_size"]
    koff = page
    kernel = data[koff:koff + hdr["kernel_size"]]
    roff = koff + ((hdr["kernel_size"] + page - 1) // page) * page
    ramdisk = data[roff:roff + hdr["ramdisk_size"]]
    return kernel, ramdisk


LINUX_VER = re.compile(rb"Linux version (\S+)")


def kernel_version(kernel):
    m = LINUX_VER.search(kernel)
    if not m:
        return None
    ver = m.group(1).decode("ascii", "replace")
    # 顺带把 "SMP PREEMPT ..." 这类线索抓出来（仅作参考，不当权威）
    tail = kernel[m.end():m.end() + 160]
    flags = re.findall(rb"\b(SMP|PREEMPT|PREEMPT_RT|mod_unload|modversions)\b", tail)
    return ver, [f.decode() for f in flags]


def find_kos(entries):
    return [e for e in entries if e["name"].endswith(".ko")]


def write_recipe(outdir, ver_info):
    os.makedirs(outdir, exist_ok=True)
    ver = ver_info[0] if ver_info else "<未知>"
    flags = ver_info[1] if ver_info else []

    with open(os.path.join(outdir, "vermagic.txt"), "w", encoding="utf-8") as f:
        f.write("# 目标 vermagic（编 ko 时必须逐字符对上）\n")
        f.write("# 第一部分来自镜像里内核的 Linux version 字符串，可信\n")
        f.write("version=%s\n" % ver)
        if flags:
            f.write("# 下面这些只是从 Image 里扫到的线索，真正的取值以目标机内核的 CONFIG 为准\n")
            f.write("# 线索=%s\n" % " ".join(sorted(set(flags))))
        f.write("#\n")
        f.write("# 拿真值的最快办法（在目标机上跑）：\n")
        f.write("#   uname -r\n")
        f.write("#   zcat /proc/config.gz | grep -E 'CONFIG_(SMP|PREEMPT|MODULE_UNLOAD|MODVERSIONS|MODULE_SIG)'\n")
        f.write("# 或者直接看现成 ko：strings /path/to/any.ko | grep vermagic\n")

    build = """#!/bin/sh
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
""" % ver

    with open(os.path.join(outdir, "build.sh"), "w", encoding="utf-8") as f:
        f.write(build)
    os.chmod(os.path.join(outdir, "build.sh"), 0o755)

    readme = """这个目录是给你编 ko 用的配方，不是 ko 本身。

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
""" % (ver, ver)

    with open(os.path.join(outdir, "README.txt"), "w", encoding="utf-8") as f:
        f.write(readme)


def main():
    ap = argparse.ArgumentParser(description="从 boot.img 提取 ksu.ko，或生成编译配方")
    ap.add_argument("boot")
    ap.add_argument("-o", "--out", default="boot-to-ko-out")
    ap.add_argument("--extract", action="store_true", help="只提取")
    ap.add_argument("--recipe", action="store_true", help="只生成配方")
    a = ap.parse_args()

    try:
        data = open(a.boot, "rb").read()
        hdr = parse_header_any(data)
        kernel, ramdisk = segments(data, hdr)
        if not ramdisk:
            raise LP.PatcherError("这个镜像没有 ramdisk 段，不是 Android boot.img？")

        print("boot.img       : v%d, page %d, ramdisk %d 字节"
              % (hdr["header_version"], hdr["page_size"], hdr["ramdisk_size"]))
        ver_info = kernel_version(kernel)
        if ver_info:
            print("内核版本       : %s%s" % (ver_info[0],
                  ("  (线索: %s)" % " ".join(sorted(set(ver_info[1])))) if ver_info[1] else ""))
        else:
            print("内核版本       : 没在 Image 里找到 Linux version 字符串")

        kind = LP.detect_comp(ramdisk)
        flat = LP.decompress(ramdisk, kind)
        entries, _ = LP.cpio_entries(flat)
        kos = find_kos(entries)
        print("ramdisk 内 ko   : %d 个%s" % (len(kos), ("（" + ", ".join(e["name"] for e in kos) + "）") if kos else ""))

        os.makedirs(a.out, exist_ok=True)
        wrote_ko = False
        mismatch = []

        if kos and not a.recipe:
            for e in kos:
                base = os.path.basename(e["name"])
                dst = os.path.join(a.out, base)
                with open(dst, "wb") as f:
                    f.write(e["data"])
                vm = LP.read_ko_vermagic(e["data"])
                print("  提取 %-20s -> %s (%d 字节)" % (base, dst, len(e["data"])))
                print("       vermagic: %s" % (vm or "（没有 vermagic 字段，可能不是真 ko）"))
                if vm and ver_info:
                    ko_ver = vm.split()[0]
                    ok = ko_ver == ver_info[0]
                    print("       与内核版本%s" % ("一致 ✓" if ok else "不一致 ✗（这个 ko 加载不进这台机器）"))
                    if not ok:
                        print("       ko: %s / 内核: %s" % (ko_ver, ver_info[0]))
                        mismatch.append((base, ko_ver))
            wrote_ko = True

        if not kos and not a.extract:
            rec = os.path.join(a.out, "build-recipe")
            write_recipe(rec, ver_info)
            print("\nramdisk 里没有 ko，不能凭空变出来。已生成编译配方：")
            print("   %s/vermagic.txt" % rec)
            print("   %s/build.sh" % rec)
            print("   %s/README.txt" % rec)
        elif not kos and a.extract:
            print("\nramdisk 里没有 .ko。--extract 只提取，不改配方。")
            return 1

        if wrote_ko:
            if mismatch:
                print("\n注意：上面 %d 个 ko 和这台机器的内核版本对不上，注进去也加载不了。" % len(mismatch))
                print("     要么从别的镜像里找对的 ko，要么用 --recipe 出配方自己编。")
                return 3
            print("\n完成。注入回 boot.img：")
            print("   python3 lkm-patcher.py boot.img boot-lkm.img --ko %s/<上面那个>.ko"
                  % a.out)
        return 0
    except LP.PatcherError as e:
        print("错误：" + str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
