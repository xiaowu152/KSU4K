# -*- coding: utf-8 -*-
"""两个命令行入口：main_lkm（lkm-patcher）、main_boot2ko（boot-to-ko）。"""

import argparse
import sys

from . import boot2ko, patcher
from .errors import KsuError


def _lkm_parser():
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
    return ap


def main_lkm(argv=None):
    ap = _lkm_parser()
    a = ap.parse_args(argv)
    try:
        if a.inspect:
            patcher.inspect_image(a.boot)
            return 0
        if a.unpack:
            patcher.unpack_image(a.boot, a.unpack)
            return 0
        if not a.out or not a.ko:
            ap.error("要注入就必须给 out 和 --ko")
        patcher.patch_image(a.boot, a.out, a.ko, a.ksud, a.rc, a.uname_r, a.force)
        return 0
    except KsuError as e:
        print("错误：" + str(e), file=sys.stderr)
        return 2


def _b2k_parser():
    ap = argparse.ArgumentParser(description="从 boot.img 提取 ksu.ko，或生成编译配方")
    ap.add_argument("boot")
    ap.add_argument("-o", "--out", default="boot-to-ko-out")
    ap.add_argument("--extract", action="store_true", help="只提取")
    ap.add_argument("--recipe", action="store_true", help="只生成配方")
    return ap


def main_boot2ko(argv=None):
    ap = _b2k_parser()
    a = ap.parse_args(argv)
    try:
        return boot2ko.run(a.boot, a.out, extract_only=a.extract, recipe_only=a.recipe)
    except KsuError as e:
        print("错误：" + str(e), file=sys.stderr)
        return 2


def main_pack(argv=None):
    """pack-boot-img：把内核 Image 换进 boot.img（v0 only）。"""
    ap = argparse.ArgumentParser(description="把内核 Image 替换进 boot.img（v0），重算 id")
    ap.add_argument("--boot", required=True, help="原始 boot.img")
    ap.add_argument("--kernel", required=True, help="新的内核 Image")
    ap.add_argument("--out", required=True, help="输出的 boot.img")
    a = ap.parse_args(argv)
    try:
        from . import packboot
        return packboot.run(a.boot, a.kernel, a.out)
    except KsuError as e:
        print("错误：" + str(e), file=sys.stderr)
        return 2
