#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KSU4K 工具自测。造样本 boot.img，跑一遍注入与 boot-to-ko，逐项断言。

    python3 tools/selftest.py

不依赖任何真实机型镜像，也不依赖 lz4/xz。全过最后打印 ALL OK。
"""
import gzip
import hashlib
import os
import random
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCHER = os.path.join(HERE, "lkm-patcher.py")
B2K = os.path.join(HERE, "boot-to-ko.py")
WORK = os.path.join(HERE, ".selftest")
PAGE = 2048

KV = b"Linux version 4.19.325-g9f2c1a (user@host) (gcc version 4.9.2) #1 SMP PREEMPT Wed Dec 2 10:00:00 CST 2026\n"


def align(n, p=PAGE):
    return (n + p - 1) // p * p


def cpio_hdr(name, mode, size, ino, mtime=0):
    body = ("070701" + "".join("%08X" % v for v in (
        ino, mode, 0, 0, 1, mtime, size, 0, 0, 0, 0, len(name) + 1, 0))).encode()
    rec = body + name.encode() + b"\x00"
    return rec + b"\x00" * ((-len(rec)) % 4)


def cpio_build(files):
    out = bytearray()
    for i, (n, d, m) in enumerate(files):
        out += cpio_hdr(n, m, len(d), 100 + i)
        out += d + b"\x00" * ((-len(d)) % 4)
    out += cpio_hdr("TRAILER!!!", 0, 0, 0)
    return bytes(out) + b"\x00" * ((-len(out)) % 512)


def make_boot(path, with_insmod=False, extra=()):
    random.seed(7)
    files = [
        ("init.rc", b"on early-init\n    write /proc/1/oom_score_adj -1000\n", 0o750),
        ("init", b"\x7fELF-fake-init", 0o750),
        ("default.prop", b"ro.secure=1\n", 0o644),
    ]
    if with_insmod:
        files += [("sbin/insmod", b"\x7fELF-fake-insmod", 0o755)]
    files += list(extra)
    rd = gzip.compress(cpio_build(files), 6)
    kernel = KV + bytes(random.getrandbits(8) for _ in range(10000))

    h = bytearray(1632)
    h[0:8] = b"ANDROID!"
    struct.pack_into("<10I", h, 8, len(kernel), 0x10008000, len(rd), 0x11000000,
                     0, 0, 0x10000100, PAGE, 0, 0)
    h[48:64] = b"KSU4K-selftest".ljust(16, b"\x00")
    h[64:576] = b"console=ttyMSM0,115200n8".ljust(512, b"\x00")

    img = bytearray(h) + b"\x00" * (PAGE - 1632)
    img += kernel + b"\x00" * (align(len(kernel)) - len(kernel))
    img += rd + b"\x00" * (align(len(rd)) - len(rd))
    img[576:596] = hashlib.sha1(
        kernel.ljust(align(len(kernel)), b"\x00")
        + rd.ljust(align(len(rd)), b"\x00")).digest()
    with open(path, "wb") as f:
        f.write(img)


def run(args, expect_fail=False, script=PATCHER):
    p = subprocess.run([sys.executable, script] + args,
                       capture_output=True, text=True)
    if expect_fail and p.returncode == 0:
        raise AssertionError("这一条本该失败，却成功了：%r" % (args,))
    if not expect_fail and p.returncode != 0:
        raise AssertionError("命令失败：%r\n%s%s" % (args, p.stdout, p.stderr))
    return p.stdout + p.stderr


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    boot = os.path.join(WORK, "boot.img")
    ko = os.path.join(WORK, "ksu.ko")
    with open(ko, "wb") as f:
        f.write(b"vermagic=4.19.325-g9f2c1a SMP preempt mod_unload modversions aarch64\n")

    print("[1] 造样本镜像")
    make_boot(boot)

    print("[2] inspect 应认出 v0 且 id 一致")
    out = run([boot, "--inspect"])
    assert "id 一致        : 是" in out, out

    print("[3] 注入")
    outimg = os.path.join(WORK, "boot-lkm.img")
    out = run([boot, outimg, "--ko", ko, "--uname-r", "4.19.325-g9f2c1a"])
    assert "加载指令已追加到 init.rc" in out, out

    print("[4] 输出镜像 id 自洽")
    assert "id 一致        : 是" in run([outimg, "--inspect"])

    print("[5] 内核段字节必须一模一样")
    k0 = open(boot, "rb").read()[PAGE:PAGE + 10000]
    k1 = open(outimg, "rb").read()[PAGE:PAGE + 10000]
    assert k0 == k1, "内核段被改动了"

    print("[6] 注入的 ko 内容一致、init.rc 真的被追加")
    rd = os.path.join(WORK, "rd")
    run([outimg, "--unpack", rd])
    assert open(os.path.join(rd, "ksu4k", "ksu.ko"), "rb").read() == open(ko, "rb").read()
    assert b"insmod /ksu4k/ksu.ko" in open(os.path.join(rd, "init.rc"), "rb").read()

    print("[7] vermagic 不匹配必须拒绝，--force 才放行")
    bad = os.path.join(WORK, "bad.ko")
    with open(bad, "wb") as f:
        f.write(b"vermagic=4.9.190 SMP mod_unload aarch64\n")
    run([boot, os.path.join(WORK, "x.img"), "--ko", bad, "--uname-r", "4.19.325-g9f2c1a"],
        expect_fail=True)
    run([boot, os.path.join(WORK, "x.img"), "--ko", bad, "--uname-r", "4.19.325-g9f2c1a",
         "--force"])

    print("[8] v1 镜像必须拒绝（注入器只做 v0）")
    v1 = os.path.join(WORK, "boot-v1.img")
    d = bytearray(open(boot, "rb").read())
    struct.pack_into("<I", d, 40, 1)
    with open(v1, "wb") as f:
        f.write(d)
    run([v1, "--inspect"], expect_fail=True)

    print("[9] ramdisk 里有 sbin/insmod 时应走 early-init")
    boot2 = os.path.join(WORK, "boot-insmod.img")
    make_boot(boot2, with_insmod=True)
    out = run([boot2, os.path.join(WORK, "y.img"), "--ko", ko, "--uname-r", "4.19.325-g9f2c1a"])
    assert "时机 early-init" in out, out

    # ---------------- boot-to-ko.py ----------------
    print("[10] boot-to-ko：从带 ko 的镜像里把 ko 提取出来")
    withko = os.path.join(WORK, "boot-withko.img")
    make_boot(withko, extra=[("ksu4k/ksu.ko", open(ko, "rb").read(), 0o644)])
    o10 = os.path.join(WORK, "o10")
    out = run([withko, "-o", o10], script=B2K)
    assert "内核版本       : 4.19.325-g9f2c1a" in out, out
    assert "与内核版本一致 ✓" in out, out

    print("[11] boot-to-ko：提取出的 ko 必须字节一致")
    got = os.path.join(o10, "ksu.ko")
    assert os.path.exists(got), "没提取出 ksu.ko"
    assert open(got, "rb").read() == open(ko, "rb").read()

    print("[12] boot-to-ko：没有 ko 时必须出配方，且不假装有 ko")
    plain = os.path.join(WORK, "boot-plain.img")
    make_boot(plain)
    o12 = os.path.join(WORK, "o12")
    out = run([plain, "-o", o12], script=B2K)
    rec = os.path.join(o12, "build-recipe")
    for f in ("vermagic.txt", "build.sh", "README.txt"):
        assert os.path.exists(os.path.join(rec, f)), "缺 %s" % f
    assert "version=4.19.325-g9f2c1a" in open(os.path.join(rec, "vermagic.txt")).read()
    assert not os.path.exists(os.path.join(o12, "ksu.ko")), "不该凭空变出 ko"

    print("[13] boot-to-ko：ko 版本不匹配时退出码非 0，不给乐观提示")
    badimg = os.path.join(WORK, "boot-badko.img")
    make_boot(badimg, extra=[("ksu4k/ksu.ko", open(bad, "rb").read(), 0o644)])
    p = subprocess.run([sys.executable, B2K, badimg, "-o", os.path.join(WORK, "o13")],
                       capture_output=True, text=True)
    assert p.returncode == 3, "退出码应为 3，实际 %d" % p.returncode
    assert "注进去也加载不了" in p.stdout

    print("[14] boot-to-ko：v1/v2 头也能读（只解析）")
    v2 = os.path.join(WORK, "boot-v2.img")
    d = bytearray(open(withko, "rb").read())
    struct.pack_into("<I", d, 40, 2)
    with open(v2, "wb") as f:
        f.write(d)
    out = run([v2, "-o", os.path.join(WORK, "o14")], script=B2K)
    assert "v2, page 2048" in out, out

    shutil.rmtree(WORK, ignore_errors=True)
    print("\nALL OK")


if __name__ == "__main__":
    main()
