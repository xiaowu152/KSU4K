# -*- coding: utf-8 -*-
"""从 .ko 里读 vermagic，从内核 Image 里读 Linux version 字符串。"""

import re
from typing import List, Optional, Tuple

VERMAGIC_MARKER = b"vermagic="
LINUX_VER_RE = re.compile(rb"Linux version (\S+)")
_FLAG_RE = re.compile(rb"\b(SMP|PREEMPT|PREEMPT_RT|mod_unload|modversions)\b")


def read_ko_vermagic(ko_bytes: bytes) -> Optional[str]:
    """返回 vermagic 字符串；找不到返回 None。"""
    i = ko_bytes.find(VERMAGIC_MARKER)
    if i < 0:
        return None
    seg = ko_bytes[i + len(VERMAGIC_MARKER):i + len(VERMAGIC_MARKER) + 128]
    end = seg.find(b"\x00")
    if end > 0:
        seg = seg[:end]
    return seg.decode("utf-8", "replace")


def kernel_version(kernel: bytes) -> Optional[Tuple[str, List[str]]]:
    """从内核 Image 里找 `Linux version <ver>`。

    返回 (version, [线索 flags...])，找不到返回 None。
    flags 只是随手扫到的线索，不当权威。
    """
    m = LINUX_VER_RE.search(kernel)
    if not m:
        return None
    ver = m.group(1).decode("ascii", "replace")
    tail = kernel[m.end():m.end() + 160]
    flags = [f.decode() for f in _FLAG_RE.findall(tail)]
    return ver, flags
