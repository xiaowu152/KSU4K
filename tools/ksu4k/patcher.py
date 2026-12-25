# -*- coding: utf-8 -*-
"""把 ksu.ko 注入 boot.img 的 ramdisk（内核段一个字节都不动）。

对外只暴露三个动作：
  inspect_image(path)      只解析，不改动
  unpack_image(path, dir)  把 ramdisk 解到目录
  patch_image(...)         注入并写出新 boot.img
"""

import os

from . import bootimg, compression, cpio
from .errors import KsuError, read_bytes
from .vermagic import read_ko_vermagic

RC_TEMPLATE = """# KSU4K LKM 自启（由 lkm-patcher.py 注入）
# %s 阶段由 init(uid 0) 直接加载，不需要运行时 root
on %s
    exec -- %s /ksu4k/ksu.ko
"""

_INSMOD_CANDIDATES = ("sbin/insmod", "bin/insmod")
_RC_CANDIDATES = ("init.rc", "sbin/init.rc")


def _load(path):
    data = read_bytes(path, "boot.img")
    hdr = bootimg.parse_header(data)
    kernel, ramdisk, second = bootimg.slice_segments(data, hdr)
    return data, hdr, kernel, ramdisk, second


def inspect_image(path):
    """解析并打印镜像信息。"""
    data, hdr, kernel, ramdisk, second = _load(path)
    kind = compression.detect(ramdisk)
    flat = compression.decompress(ramdisk, kind)
    comp = bootimg.compute_id(kernel, ramdisk, second, hdr.page_size)
    print("header_version : %d" % hdr.header_version)
    print("page_size      : %d" % hdr.page_size)
    print("kernel_size    : %d" % hdr.kernel_size)
    print("ramdisk_size   : %d  (%s -> %d 解压后)" % (hdr.ramdisk_size, kind, len(flat)))
    print("second_size    : %d" % hdr.second_size)
    print("cmdline        : %s" % hdr.cmdline)
    print("cmdline(extra) : %s" % hdr.extra_cmdline)
    print("header id      : %s" % hdr.img_id[:bootimg.ID_LEN].hex())
    print("recomputed id  : %s" % comp.hex())
    print("id 一致        : %s" % ("是" if comp == hdr.img_id[:bootimg.ID_LEN]
                                    else "否（镜像可能被改过或本来就是拼的）"))
    entries, _ = cpio.parse(flat)
    print("ramdisk 内 .rc 文件：")
    for e in entries:
        if e.name.endswith(".rc"):
            print("   ", e.name)


def unpack_image(path, outdir):
    """把 ramdisk 里的普通文件解到 outdir。"""
    data, hdr, kernel, ramdisk, second = _load(path)
    kind = compression.detect(ramdisk)
    flat = compression.decompress(ramdisk, kind)
    entries, _ = cpio.parse(flat)
    os.makedirs(outdir, exist_ok=True)
    for e in entries:
        rel = e.name.lstrip("/")
        if rel.startswith("dev") or e.mode & 0o040000:
            continue  # 跳过设备节点/目录
        dst = os.path.join(outdir, rel)
        parent = os.path.dirname(dst)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(dst, "wb") as f:
            f.write(e.data)
    print("解出 %d 个文件到 %s（%s 压缩）" % (len(entries), outdir, kind))


def patch_image(boot, out, ko, ksud=None, rc=None, uname_r=None, force=False):
    """把 ko（以及可选的 ksud / rc）注入 boot.img 的 ramdisk。"""
    data, hdr, kernel, ramdisk, second = _load(boot)
    kind = compression.detect(ramdisk)
    flat = compression.decompress(ramdisk, kind)

    ko_bytes = read_bytes(ko, "ko")
    vm = read_ko_vermagic(ko_bytes)
    print("ko vermagic    : %s" % (vm or "（没找到 vermagic 字段）"))
    if uname_r:
        print("目标 uname -r  : %s" % uname_r)
        if vm and vm.split()[0] != uname_r.split()[0]:
            print("!! 警告：ko 的版本串和 uname -r 不一致，内核会拒绝加载")
            if not force:
                raise KsuError("vermagic 不匹配，加 --force 才会继续（但不建议）")

    entries, _ = cpio.parse(flat)
    names = {e.name for e in entries}
    extra = [cpio.CpioEntry("ksu4k/ksu.ko", 0o644, ko_bytes)]
    if ksud:
        extra.append(cpio.CpioEntry("ksu4k/ksud", 0o755, read_bytes(ksud, "ksud")))

    stage = insmod_path = None
    target_rc = None
    if rc:
        extra.append(cpio.CpioEntry("ksu4k/ksu4k-init.rc", 0o644, read_bytes(rc, "rc")))
        print("注意：自定义 rc 作为独立文件注入，需要你自己在 init.rc 里 import")
    else:
        insmod_in_rd = next((n for n in _INSMOD_CANDIDATES if n in names), None)
        if insmod_in_rd:
            stage, insmod_path = "early-init", "/" + insmod_in_rd
        else:
            stage, insmod_path = "post-fs-data", "/system/bin/insmod"
            print("提示：ramdisk 里没有 insmod，改用 post-fs-data + /system/bin/insmod")
        rcbody = (RC_TEMPLATE % (stage, stage, insmod_path)).encode("utf-8")
        target_rc = next((n for n in _RC_CANDIDATES if n in names), None)
        if target_rc is None:
            print("!! ramdisk 里没有 init.rc，rc 只能放成独立文件，需你手动 import 才生效")
            extra.append(cpio.CpioEntry("ksu4k/ksu4k-init.rc", 0o644, rcbody))

    for e in extra:
        if e.name in names:
            raise KsuError("ramdisk 里已经有 %s，不覆盖（先 --unpack 手动处理）" % e.name)

    if target_rc:
        for e in entries:
            if e.name == target_rc:
                e.data = e.data.rstrip(b"\x00") + b"\n" + rcbody
        print("加载指令已追加到 %s（时机 %s，insmod %s）" % (target_rc, stage, insmod_path))
    entries.extend(extra)

    new_flat = cpio.serialize(entries)
    new_ramdisk = compression.compress(new_flat, kind)
    img = bootimg.build_v0_image(data, hdr, kernel, new_ramdisk, second)

    outdir = os.path.dirname(os.path.abspath(out))
    os.makedirs(outdir, exist_ok=True)
    with open(out, "wb") as f:
        f.write(img)

    new_id = bootimg.compute_id(kernel, new_ramdisk, second, hdr.page_size)
    print("---")
    print("内核段         : %d 字节（原样保留，未改动）" % len(kernel))
    print("ramdisk        : %d -> %d 字节（%s）" % (hdr.ramdisk_size, len(new_ramdisk), kind))
    print("注入文件       : " + ", ".join(e.name for e in extra))
    print("新 id          : %s" % new_id.hex())
    print("输出           : %s (%d 字节)" % (out, len(img)))
