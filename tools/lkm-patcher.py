#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KSU4K · LKM 注入器入口（lkm-patcher.py）。

实现全在 tools/ksu4k/ 包里；本文件只负责把命令行转进去，旧用法不变：

  python3 tools/lkm-patcher.py boot.img --inspect
  python3 tools/lkm-patcher.py boot.img --unpack ramdisk/
  python3 tools/lkm-patcher.py boot.img out.img --ko ksu.ko [--ksud ksud] [--uname-r ...]

依赖：python3 标准库。ramdisk 若是 lz4/xz，需要系统里有 lz4 / xz 命令。
"""

import sys

from ksu4k.cli import main_lkm

if __name__ == "__main__":
    sys.exit(main_lkm())
