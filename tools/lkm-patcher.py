#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KSU4K · LKM 注入器原型 (lkm-patcher.py)

作用：把用户自己的 ksu.ko / ksud 塞进 boot.img 的 ramdisk，内核段一个字节都不动。
      —— 这样不需要重编内核 Image，也不需要运行时 insmod 权限。

支持：Android boot image header v0（4.x 老设备绝大多数是 v0）。
      v1/v2 目前明确拒绝，不做半成品。

用法：
  python3 lkm-patcher.py boot.img out.img --ko ksu.ko [--ksud ksud] [--rc init.rc 片段]
  python3 lkm-patcher.py boot.img --inspect          只解析，不改动
  python3 lkm-patcher.py boot.img --unpack ramdisk/  解出 ramdisk 目录（查看现有 rc）

依赖：python3 标准库。ramdisk 若是 lz4/lzma，需要系统里有 lz4 / xz 命令。

注意：本工具的职责是"打包"，不负责编 .ko。ko 必须与目标内核的
      uname -r / vermagic 完全一致，否则内核会拒绝加载。
"""

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile

MAGIC = b"ANDROID!"
BOOT_MAGIC_SIZE = 8


class PatcherError(Exception):
    pass


# ---------------------------------------------------------------- header v0

def parse_header(data):
    if len(data) < 1632:
        raise PatcherError("文件太小，不像 boot image（< 1632 字节）")
    if data[:8] != MAGIC:
        raise PatcherError("魔数不对：前 8 字节不是 ANDROID!，这不是 boot.img")

    off = 8
    fields = struct.unpack_from("<10I", data, off)  # 10 个 u32
    (kernel_size, kernel_addr, ramdisk_size, ramdisk_addr,
     second_size, second_addr, tags_addr, page_size,
     header_version, os_version) = fields
    off += 40

    name = data[off:off + 16].split(b"\x00")[0].decode("utf-8", "replace")
    off += 16
    cmdline = data[off:off + 512].split(b"\x00")[0].decode("utf-8", "replace")
    off += 512
    img_id = data[off:off + 32]
    off += 32
    extra_cmdline = data[off:off + 1024].split(b"\x00")[0].decode("utf-8", "replace")

    if header_version != 0:
        raise PatcherError(
            "header_version=%d，本原型只支持 v0。v1/v2 的布局不同，"
            "硬做容易产出刷了开不了机的包，所以直接拒绝。" % header_version)
    if page_size not in (2048, 4096, 8192, 16384):
        raise PatcherError("page_size=%d 不像合法值（2048/4096/8192/16384）" % page_size)

    hdr = dict(kernel_size=kernel_size, kernel_addr=kernel_addr,
               ramdisk_size=ramdisk_size, ramdisk_addr=ramdisk_addr,
               second_size=second_size, second_addr=second_addr,
               tags_addr=tags_addr, page_size=page_size,
               header_version=header_version, os_version=os_version,
               name=name, cmdline=cmdline, extra_cmdline=extra_cmdline,
               id=img_id)
    return hdr


def align(n, page):
    return (n + page - 1) // page * page


def slice_segments(data, hdr):
    page = hdr["page_size"]
    p = page
    kernel = data[p:p + hdr["kernel_size"]]
    p += align(hdr["kernel_size"], page)
    ramdisk = data[p:p + hdr["ramdisk_size"]]
    p += align(hdr["ramdisk_size"], page)
    second = data[p:p + hdr["second_size"]] if hdr["second_size"] else b""
    return kernel, ramdisk, second


def compute_id(kernel, ramdisk, second, page):
    h = hashlib.sha1()
    for seg in (kernel, ramdisk, second):
        if not seg:
            continue
        h.update(seg)
        pad = align(len(seg), page) - len(seg)
        if pad:
            h.update(b"\x00" * pad)
    return h.digest()  # 20 字节


# ---------------------------------------------------------------- ramdisk

COMP_MAGIC = {
    b"\x1f\x8b": "gz",
    b"\xfd7zXZ\x00": "xz",
    b"\x04\x22\x4d\x18": "lz4legacy",
    b"\x02\x21\x4c\x18": "lz4",
    b"\x5d\x00\x00": "lzma",
    b"070701": "cpio",
    b"070702": "cpio",
}


def detect_comp(b):
    for m, name in COMP_MAGIC.items():
        if b.startswith(m):
            return name
    return "unknown"


def decompress(blob, kind):
    if kind in ("cpio",):
        return blob
    if kind == "gz":
        import gzip
        return gzip.decompress(blob)
    if kind == "xz":
        return subprocess.run(["xz", "-dc"], input=blob, capture_output=True,
                              check=True).stdout
    if kind == "lzma":
        import lzma
        return lzma.decompress(blob)
    if kind in ("lz4", "lz4legacy"):
        if not shutil.which("lz4"):
            raise PatcherError("ramdisk 是 lz4，但系统里没有 lz4 命令，装一个再跑")
        r = subprocess.run(["lz4", "-dc"], input=blob, capture_output=True)
        if r.returncode != 0:
            # legacy 帧用 -l 再试一次
            r = subprocess.run(["lz4", "-dc", "-l"], input=blob, capture_output=True)
        if r.returncode != 0:
            raise PatcherError("lz4 解压失败：" + r.stderr.decode("utf-8", "replace")[:200])
        return r.stdout
    raise PatcherError("无法识别的 ramdisk 压缩格式")


def compress(blob, kind):
    if kind == "cpio":
        return blob
    if kind == "gz":
        import gzip
        return gzip.compress(blob, compresslevel=6)
    if kind == "xz":
        return subprocess.run(["xz", "-zc", "-9"], input=blob, capture_output=True,
                              check=True).stdout
    if kind == "lzma":
        import lzma
        return lzma.compress(blob)
    if kind in ("lz4", "lz4legacy"):
        if not shutil.which("lz4"):
            raise PatcherError("需要 lz4 命令才能重新压缩")
        args = ["lz4", "-zc", "-l"] if kind == "lz4legacy" else ["lz4", "-zc", "-12"]
        r = subprocess.run(args, input=blob, capture_output=True)
        if r.returncode != 0:
            raise PatcherError("lz4 压缩失败：" + r.stderr.decode("utf-8", "replace")[:200])
        return r.stdout
    raise PatcherError("不支持的压缩格式：" + kind)


# ---------------------------------------------------------------- cpio newc

def cpio_entries(buf):
    """返回 [(name, mode, data)]，并忽略 TRAILER。"""
    out = []
    p = 0
    n = len(buf)
    while p + 110 <= n:
        if buf[p:p + 6] not in (b"070701", b"070702"):
            raise PatcherError("cpio 结构损坏：偏移 %d 处不是 070701" % p)
        hdr = buf[p + 6:p + 110]
        vals = [int(hdr[i:i + 8], 16) for i in range(0, 104, 8)]
        (ino, mode, uid, gid, nlink, mtime, filesize, devmaj, devmin,
         rdevmaj, rdevmin, namesize, check) = vals
        name = buf[p + 110:p + 110 + namesize - 1].decode("utf-8", "replace")
        name_end = p + 110 + namesize
        name_end = (name_end + 3) // 4 * 4
        data = buf[name_end:name_end + filesize]
        data_end = name_end + filesize
        data_end = (data_end + 3) // 4 * 4
        if name == "TRAILER!!!":
            return out, p  # 返回 trailer 起点
        out.append(dict(name=name, mode=mode, data=data, mtime=mtime))
        p = data_end
    raise PatcherError("cpio 里没找到 TRAILER!!!")


def _cpio_hdr(name, mode, size, ino, mtime):
    namesize = len(name) + 1
    body = (
        "070701"
        + "".join("%08X" % v for v in (
            ino, mode, 0, 0, 1, mtime, size, 0, 0, 0, 0, namesize, 0))
    ).encode("ascii")
    rec = body + name.encode("utf-8") + b"\x00"
    rec += b"\x00" * ((-len(rec)) % 4)
    return rec


def cpio_add(buf, files, mtime=0):
    """files: [(name, data, mode)]，插入到 TRAILER 之前。"""
    entries, trailer_off = cpio_entries(buf)
    existing = {e["name"] for e in entries}
    for name, _, _ in files:
        if name in existing:
            raise PatcherError("ramdisk 里已经有 %s，不覆盖（先手动删掉再注入）" % name)

    out = bytearray(buf[:trailer_off])
    for idx, (name, data, mode) in enumerate(files):
        out += _cpio_hdr(name, mode, len(data), 100000 + idx, mtime)
        out += data
        out += b"\x00" * ((-len(data)) % 4)

    # trailer 原样接回（重新写一份，避免偏移错位）
    out += _cpio_hdr("TRAILER!!!", 0, 0, 0, 0)
    out += b"\x00" * ((-len(out)) % 512)
    return bytes(out)


def entries_to_cpio(entries, mtime=0):
    """把 entries（name/mode/data）重新序列化成 cpio newc。"""
    out = bytearray()
    for i, e in enumerate(entries):
        out += _cpio_hdr(e["name"], e["mode"], len(e["data"]), 1000 + i, mtime)
        out += e["data"]
        out += b"\x00" * ((-len(e["data"])) % 4)
    out += _cpio_hdr("TRAILER!!!", 0, 0, 0, 0)
    out += b"\x00" * ((-len(out)) % 512)
    return bytes(out)


# ---------------------------------------------------------------- vermagic

def read_ko_vermagic(ko_bytes):
    marker = b"vermagic="
    i = ko_bytes.find(marker)
    if i < 0:
        return None
    seg = ko_bytes[i + len(marker):i + len(marker) + 128]
    end = seg.find(b"\x00")
    if end > 0:
        seg = seg[:end]
    return seg.decode("utf-8", "replace")


# ---------------------------------------------------------------- main

RC_TEMPLATE = """# KSU4K LKM 自启（由 lkm-patcher.py 注入）
# %s 阶段由 init(uid 0) 直接加载，不需要运行时 root
on %s
    exec -- %s /ksu4k/ksu.ko
"""


def cmd_inspect(path):
    data = open(path, "rb").read()
    hdr = parse_header(data)
    kernel, ramdisk, second = slice_segments(data, hdr)
    kind = detect_comp(ramdisk)
    flat = decompress(ramdisk, kind)
    comp = compute_id(kernel, ramdisk, second, hdr["page_size"])
    print("header_version : %d" % hdr["header_version"])
    print("page_size      : %d" % hdr["page_size"])
    print("kernel_size    : %d" % hdr["kernel_size"])
    print("ramdisk_size   : %d  (%s -> %d 解压后)" % (hdr["ramdisk_size"], kind, len(flat)))
    print("second_size    : %d" % hdr["second_size"])
    print("cmdline        : %s" % hdr["cmdline"])
    print("cmdline(extra) : %s" % hdr["extra_cmdline"])
    print("header id      : %s" % hdr["id"][:20].hex())
    print("recomputed id  : %s" % comp.hex())
    print("id 一致        : %s" % ("是" if comp == hdr["id"][:20] else "否（镜像可能被改过或本来就是拼的）"))
    entries, _ = cpio_entries(flat)
    print("ramdisk 内 .rc 文件：")
    for e in entries:
        n = e["name"]
        if n.endswith(".rc"):
            print("   ", n)
    return 0


def cmd_unpack(path, outdir):
    data = open(path, "rb").read()
    hdr = parse_header(data)
    _, ramdisk, _ = slice_segments(data, hdr)
    kind = detect_comp(ramdisk)
    flat = decompress(ramdisk, kind)
    entries, _ = cpio_entries(flat)
    os.makedirs(outdir, exist_ok=True)
    for e in entries:
        rel = e["name"].lstrip("/")
        if rel.startswith("dev") or e["mode"] & 0o040000:
            continue  # 跳过设备节点/目录
        dst = os.path.join(outdir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as f:
            f.write(e["data"])
    print("解出 %d 个文件到 %s（%s 压缩）" % (len(entries), outdir, kind))
    return 0


def cmd_patch(boot, out, ko, ksud, rc, uname_r, force):
    data = open(boot, "rb").read()
    hdr = parse_header(data)
    kernel, ramdisk, second = slice_segments(data, hdr)
    kind = detect_comp(ramdisk)
    flat = decompress(ramdisk, kind)

    ko_bytes = open(ko, "rb").read()
    vm = read_ko_vermagic(ko_bytes)
    print("ko vermagic    : %s" % (vm or "（没找到 vermagic 字段）"))
    if uname_r:
        print("目标 uname -r  : %s" % uname_r)
        if vm and not vm.split()[0] == uname_r.split()[0]:
            print("!! 警告：ko 的版本串和 uname -r 不一致，内核会拒绝加载")
            if not force:
                raise PatcherError("vermagic 不匹配，加 --force 才会继续（但不建议）")

    entries, _ = cpio_entries(flat)
    names = {e["name"] for e in entries}
    extra = [("ksu4k/ksu.ko", ko_bytes, 0o644)]
    if ksud:
        extra.append(("ksu4k/ksud", open(ksud, "rb").read(), 0o755))

    stage = insmod_path = None
    target_rc = None
    if rc:
        rcbody = open(rc, "rb").read()
        extra.append(("ksu4k/ksu4k-init.rc", rcbody, 0o644))
        print("注意：自定义 rc 作为独立文件注入，需要你自己在 init.rc 里 import")
    else:
        insmod_in_rd = next((n for n in ("sbin/insmod", "bin/insmod") if n in names), None)
        if insmod_in_rd:
            stage, insmod_path = "early-init", "/" + insmod_in_rd
        else:
            stage, insmod_path = "post-fs-data", "/system/bin/insmod"
            print("提示：ramdisk 里没有 insmod，改用 post-fs-data + /system/bin/insmod")
        rcbody = (RC_TEMPLATE % (stage, stage, insmod_path)).encode("utf-8")
        target_rc = next((n for n in ("init.rc", "sbin/init.rc") if n in names), None)
        if target_rc is None:
            print("!! ramdisk 里没有 init.rc，rc 只能放成独立文件，需你手动 import 才生效")
            extra.append(("ksu4k/ksu4k-init.rc", rcbody, 0o644))

    for name, _, _ in extra:
        if name in names:
            raise PatcherError("ramdisk 里已经有 %s，不覆盖（先 --unpack 手动处理）" % name)

    if target_rc:
        for e in entries:
            if e["name"] == target_rc:
                e["data"] = e["data"].rstrip(b"\x00") + b"\n" + rcbody
        print("加载指令已追加到 %s（时机 %s，insmod %s）" % (target_rc, stage, insmod_path))
    for name, fdata, fmode in extra:
        entries.append(dict(name=name, mode=fmode, data=fdata, mtime=0))

    new_flat = entries_to_cpio(entries)
    new_ramdisk = compress(new_flat, kind)

    page = hdr["page_size"]
    new_hdr = bytearray(data[:1632])
    struct.pack_into("<I", new_hdr, 16, len(new_ramdisk))          # ramdisk_size
    # 重新拼整镜像
    img = bytearray(data[:page])
    img[:1632] = new_hdr
    body = bytearray()
    body += kernel + b"\x00" * (align(len(kernel), page) - len(kernel))
    body += new_ramdisk + b"\x00" * (align(len(new_ramdisk), page) - len(new_ramdisk))
    if second:
        body += second + b"\x00" * (align(len(second), page) - len(second))
    img += body

    new_id = compute_id(kernel, new_ramdisk, second, page)
    img[8 + 40 + 16 + 512:8 + 40 + 16 + 512 + 20] = new_id

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "wb") as f:
        f.write(img)

    print("---")
    print("内核段         : %d 字节（原样保留，未改动）" % len(kernel))
    print("ramdisk        : %d -> %d 字节（%s）" % (hdr["ramdisk_size"], len(new_ramdisk), kind))
    print("注入文件       : " + ", ".join(n for n, _, _ in extra))
    print("新 id          : %s" % new_id.hex())
    print("输出           : %s (%d 字节)" % (out, len(img)))
    return 0


def main():
    ap = argparse.ArgumentParser(description="把 ksu.ko 注入 boot.img 的 ramdisk（内核段不动）")
    ap.add_argument("boot", help="原始 boot.img")
    ap.add_argument("out", nargs="?", help="输出的 boot.img")
    ap.add_argument("--ko", help="你自己的 ksu.ko")
    ap.add_argument("--ksud", help="ksud 用户态二进制")
    ap.add_argument("--rc", help="自定义 init rc 片段（默认用内置模板）")
    ap.add_argument("--uname-r", help="目标机 uname -r，用于校验 vermagic")
    ap.add_argument("--force", action="store_true", help="vermagic 不匹配也继续")
    ap.add_argument("--inspect", action="store_true", help="只解析")
    ap.add_argument("--unpack", metavar="DIR", help="把 ramdisk 解到目录")
    a = ap.parse_args()

    try:
        if a.inspect:
            return cmd_inspect(a.boot)
        if a.unpack:
            return cmd_unpack(a.boot, a.unpack)
        if not a.out or not a.ko:
            ap.error("要注入就必须给 out 和 --ko")
        return cmd_patch(a.boot, a.out, a.ko, a.ksud, a.rc, a.uname_r, a.force)
    except PatcherError as e:
        print("错误：" + str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
