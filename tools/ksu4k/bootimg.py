# -*- coding: utf-8 -*-
"""Android boot image header 解析与 v0 重打包。

布局（v0，header 1632 字节）：
  0    magic "ANDROID!"
  8    10 个 u32：kernel_size, kernel_addr, ramdisk_size, ramdisk_addr,
       second_size, second_addr, tags_addr, page_size, header_version, os_version
  48   name[16]
  64   cmdline[512]
  576  id[32]（实际写前 20 字节 SHA-1）
  608  extra_cmdline[1024]

v1 在 1632 之后多 16 字节，v2 再多 12 字节。本工具只读 v1/v2，不做重打包。
"""

import hashlib
import struct
from dataclasses import dataclass
from typing import Tuple

from .errors import KsuError

MAGIC = b"ANDROID!"
HEADER_BASE_SIZE = 1632
HEADER_SIZES = {0: 1632, 1: 1648, 2: 1660}
ID_OFFSET = 576           # 8 + 40 + 16 + 512
ID_LEN = 20
VALID_PAGE_SIZES = (2048, 4096, 8192, 16384)


@dataclass(frozen=True)
class BootHeader:
    kernel_size: int
    kernel_addr: int
    ramdisk_size: int
    ramdisk_addr: int
    second_size: int
    second_addr: int
    tags_addr: int
    page_size: int
    header_version: int
    os_version: int
    name: str
    cmdline: str
    extra_cmdline: str
    img_id: bytes


def align_up(n: int, page: int) -> int:
    return (n + page - 1) // page * page


def parse_header(data: bytes, *, allow_newer: bool = False) -> BootHeader:
    """解析 boot header。

    默认只接受 v0（因为只有 v0 能安全重打包）；allow_newer=True 时
    允许 v1/v2 做只读解析。
    """
    if len(data) < HEADER_BASE_SIZE:
        raise KsuError("文件太小，不像 boot image（< 1632 字节）")
    if data[:8] != MAGIC:
        raise KsuError("魔数不对：前 8 字节不是 ANDROID!，这不是 boot.img")

    (kernel_size, kernel_addr, ramdisk_size, ramdisk_addr,
     second_size, second_addr, tags_addr, page_size,
     header_version, os_version) = struct.unpack_from("<10I", data, 8)

    off = 48
    name = data[off:off + 16].split(b"\x00")[0].decode("utf-8", "replace")
    cmdline = data[64:576].split(b"\x00")[0].decode("utf-8", "replace")
    img_id = data[576:608]
    extra_cmdline = data[608:1632].split(b"\x00")[0].decode("utf-8", "replace")

    if header_version not in HEADER_SIZES:
        raise KsuError("header_version=%d 不认识（支持 0/1/2）" % header_version)
    if header_version != 0 and not allow_newer:
        raise KsuError(
            "header_version=%d，本工具只支持 v0 重打包。v1/v2 的布局不同，"
            "硬做容易产出刷了开不了机的包，所以直接拒绝。" % header_version)
    if len(data) < HEADER_SIZES[header_version]:
        raise KsuError("文件长度不够容纳 v%d header" % header_version)
    if page_size not in VALID_PAGE_SIZES:
        raise KsuError("page_size=%d 不像合法值（2048/4096/8192/16384）" % page_size)

    return BootHeader(
        kernel_size=kernel_size, kernel_addr=kernel_addr,
        ramdisk_size=ramdisk_size, ramdisk_addr=ramdisk_addr,
        second_size=second_size, second_addr=second_addr,
        tags_addr=tags_addr, page_size=page_size,
        header_version=header_version, os_version=os_version,
        name=name, cmdline=cmdline, extra_cmdline=extra_cmdline,
        img_id=img_id,
    )


def slice_segments(data: bytes, hdr: BootHeader) -> Tuple[bytes, bytes, bytes]:
    """切出 (kernel, ramdisk, second)。段按 page_size 对齐。"""
    page = hdr.page_size
    p = page
    kernel = data[p:p + hdr.kernel_size]
    p += align_up(hdr.kernel_size, page)
    ramdisk = data[p:p + hdr.ramdisk_size]
    p += align_up(hdr.ramdisk_size, page)
    second = data[p:p + hdr.second_size] if hdr.second_size else b""
    return kernel, ramdisk, second


def compute_id(kernel: bytes, ramdisk: bytes, second: bytes, page: int) -> bytes:
    """按 AOSP update_sha 算法重算 id：各段分别按 page 补零后拼起来做 SHA-1。"""
    h = hashlib.sha1()
    for seg in (kernel, ramdisk, second):
        if not seg:
            continue
        h.update(seg)
        pad = align_up(len(seg), page) - len(seg)
        if pad:
            h.update(b"\x00" * pad)
    return h.digest()


def build_v0_image(original: bytes, hdr: BootHeader, kernel: bytes,
                   ramdisk: bytes, second: bytes) -> bytes:
    """用给定的三段重拼一个 v0 boot image（header 里的 size 和 id 都会重算）。"""
    if hdr.header_version != 0:
        raise KsuError("只有 v0 支持重打包")
    page = hdr.page_size

    head = bytearray(original[:page])
    struct.pack_into("<I", head, 8, len(kernel))
    struct.pack_into("<I", head, 16, len(ramdisk))
    struct.pack_into("<I", head, 24, len(second))
    new_id = compute_id(kernel, ramdisk, second, page)
    head[ID_OFFSET:ID_OFFSET + ID_LEN] = new_id

    out = bytearray(head)
    for seg in (kernel, ramdisk, second):
        if not seg:
            continue
        out += seg
        out += b"\x00" * (align_up(len(seg), page) - len(seg))
    return bytes(out)
