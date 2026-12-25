# -*- coding: utf-8 -*-
"""cpio newc（070701 / 070702）的解析与序列化。

格式：110 字节 ASCII header（"070701" + 13 个 8 位十六进制字段），
随后是 name（按 4 字节对齐）和 data（按 4 字节对齐），最后以
TRAILER!!! 结尾。
"""

from dataclasses import dataclass
from typing import List, Tuple

from .errors import KsuError

NEWC_MAGICS = (b"070701", b"070702")


@dataclass
class CpioEntry:
    name: str
    mode: int
    data: bytes
    mtime: int = 0


def _align4(n: int) -> int:
    return (n + 3) // 4 * 4


def parse(buf: bytes) -> Tuple[List[CpioEntry], int]:
    """返回 ([entry...], trailer 起始偏移)。TRAILER 本身不在列表里。"""
    out: List[CpioEntry] = []
    p = 0
    n = len(buf)
    while p + 110 <= n:
        if buf[p:p + 6] not in NEWC_MAGICS:
            raise KsuError("cpio 结构损坏：偏移 %d 处不是 070701" % p)
        hdr = buf[p + 6:p + 110]
        vals = [int(hdr[i:i + 8], 16) for i in range(0, 104, 8)]
        (ino, mode, uid, gid, nlink, mtime, filesize, devmaj, devmin,
         rdevmaj, rdevmin, namesize, check) = vals
        if namesize <= 0:
            raise KsuError("cpio 结构损坏：偏移 %d 处 namesize 非法" % p)
        name = buf[p + 110:p + 110 + namesize - 1].decode("utf-8", "replace")
        name_end = _align4(p + 110 + namesize)
        data = buf[name_end:name_end + filesize]
        data_end = _align4(name_end + filesize)
        if name == "TRAILER!!!":
            return out, p
        out.append(CpioEntry(name=name, mode=mode, data=data, mtime=mtime))
        p = data_end
    raise KsuError("cpio 里没找到 TRAILER!!!")


def _header(name: str, mode: int, size: int, ino: int, mtime: int = 0) -> bytes:
    namesize = len(name) + 1
    body = (
        "070701"
        + "".join("%08X" % v for v in (
            ino, mode, 0, 0, 1, mtime, size, 0, 0, 0, 0, namesize, 0))
    ).encode("ascii")
    rec = body + name.encode("utf-8") + b"\x00"
    rec += b"\x00" * ((-len(rec)) % 4)
    return rec


def serialize(entries: List[CpioEntry]) -> bytes:
    """把 entries 重新序列化为 cpio newc（inode 重新编号，mtime 归零）。"""
    out = bytearray()
    for i, e in enumerate(entries):
        out += _header(e.name, e.mode, len(e.data), 1000 + i, 0)
        out += e.data
        out += b"\x00" * ((-len(e.data)) % 4)
    out += _header("TRAILER!!!", 0, 0, 0, 0)
    out += b"\x00" * ((-len(out)) % 512)
    return bytes(out)
