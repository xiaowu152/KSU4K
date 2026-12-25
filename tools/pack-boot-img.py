#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KSU4K · pack-boot-img：把内核 Image 换进 boot.img（v0），重算 id。

用法：
  python3 tools/pack-boot-img.py --boot boot.img --kernel Image --out boot.ksu4k.img

只支持 header v0；v1/v2 直接拒绝（和 lkm-patcher 一个原则：不做半成品）。
"""

import sys

from ksu4k.cli import main_pack

if __name__ == "__main__":
    sys.exit(main_pack())
