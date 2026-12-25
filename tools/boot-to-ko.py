#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KSU4K · boot-to-ko 入口（boot-to-ko.py）。

输入一个 boot.img：
  A. ramdisk 里本来就有 ko —— 提取出来，并和内核 Image 的版本串对一遍；
  B. 没有 ko —— 生成编译配方（vermagic.txt / build.sh / README.txt），
     绝不假装能从 boot.img 变出 ko。

用法：
  python3 tools/boot-to-ko.py boot.img -o out/
  python3 tools/boot-to-ko.py boot.img -o out/ --extract  只提取
  python3 tools/boot-to-ko.py boot.img -o out/ --recipe   只出配方

支持 header v0 / v1 / v2（只读）。实现见 tools/ksu4k/boot2ko.py。
"""

import sys

from ksu4k.cli import main_boot2ko

if __name__ == "__main__":
    sys.exit(main_boot2ko())
