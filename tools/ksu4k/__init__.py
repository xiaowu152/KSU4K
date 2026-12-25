# -*- coding: utf-8 -*-
"""KSU4K 的 boot.img 工具链。

模块划分：
  bootimg     —— Android boot image header v0/v1/v2 解析、v0 重打包、id 重算
  compression —— ramdisk 压缩格式识别与解压/压缩
  cpio        —— cpio newc 读写
  vermagic    —— .ko 的 vermagic / 内核 Image 的版本串
  patcher     —— 把 ko 注入 boot.img（lkm-patcher 的实现）
  boot2ko     —— 从 boot.img 提取 ko 或生成编译配方（boot-to-ko 的实现）
  cli         —— 两个命令行入口

对外脚本仍是 tools/lkm-patcher.py、tools/boot-to-ko.py，它们只是薄入口。
"""

__version__ = "0.2.0"
