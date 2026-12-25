# -*- coding: utf-8 -*-
"""ramdisk 压缩格式的识别与解压/压缩。

gz / lzma 走标准库；xz / lz4 需要系统里有对应命令。
"""

import gzip
import lzma
import shutil
import subprocess

from .errors import KsuError

COMP_MAGIC = {
    b"\x1f\x8b": "gz",
    b"\xfd7zXZ\x00": "xz",
    b"\x04\x22\x4d\x18": "lz4legacy",
    b"\x02\x21\x4c\x18": "lz4",
    b"\x5d\x00\x00": "lzma",
    b"070701": "cpio",
    b"070702": "cpio",
}

SUPPORTED = ("cpio", "gz", "xz", "lzma", "lz4", "lz4legacy")


def detect(blob: bytes) -> str:
    """根据魔数判断压缩格式；不认识返回 unknown。"""
    for magic, name in COMP_MAGIC.items():
        if blob.startswith(magic):
            return name
    return "unknown"


def _run(cmd, blob, errmsg):
    try:
        r = subprocess.run(cmd, input=blob, capture_output=True)
    except FileNotFoundError:
        raise KsuError("系统里没有 %s 命令，装一个再跑" % cmd[0])
    if r.returncode != 0:
        raise KsuError(errmsg + "：" + r.stderr.decode("utf-8", "replace")[:200])
    return r.stdout


def decompress(blob: bytes, kind: str) -> bytes:
    if kind == "cpio":
        return blob
    if kind == "gz":
        try:
            return gzip.decompress(blob)
        except OSError as e:
            raise KsuError("gzip 解压失败：%s" % e)
    if kind == "xz":
        if not shutil.which("xz"):
            raise KsuError("ramdisk 是 xz，但系统里没有 xz 命令，装一个再跑")
        return _run(["xz", "-dc"], blob, "xz 解压失败")
    if kind == "lzma":
        try:
            return lzma.decompress(blob)
        except lzma.LZMAError as e:
            raise KsuError("lzma 解压失败：%s" % e)
    if kind in ("lz4", "lz4legacy"):
        if not shutil.which("lz4"):
            raise KsuError("ramdisk 是 lz4，但系统里没有 lz4 命令，装一个再跑")
        try:
            r = subprocess.run(["lz4", "-dc"], input=blob, capture_output=True)
            out = r.stdout if r.returncode == 0 else None
            if out is None:
                r = subprocess.run(["lz4", "-dc", "-l"], input=blob, capture_output=True)
                out = r.stdout if r.returncode == 0 else None
        except FileNotFoundError:
            raise KsuError("系统里没有 lz4 命令，装一个再跑")
        if out is None:
            raise KsuError("lz4 解压失败：" + r.stderr.decode("utf-8", "replace")[:200])
        return out
    raise KsuError("无法识别的 ramdisk 压缩格式")


def compress(blob: bytes, kind: str) -> bytes:
    if kind == "cpio":
        return blob
    if kind == "gz":
        return gzip.compress(blob, compresslevel=6)
    if kind == "xz":
        if not shutil.which("xz"):
            raise KsuError("需要 xz 命令才能重新压缩")
        return _run(["xz", "-zc", "-9"], blob, "xz 压缩失败")
    if kind == "lzma":
        return lzma.compress(blob, format=lzma.FORMAT_ALONE)
    if kind in ("lz4", "lz4legacy"):
        if not shutil.which("lz4"):
            raise KsuError("需要 lz4 命令才能重新压缩")
        args = ["lz4", "-zc", "-l"] if kind == "lz4legacy" else ["lz4", "-zc", "-12"]
        return _run(args, blob, "lz4 压缩失败")
    raise KsuError("不支持的压缩格式：" + kind)
