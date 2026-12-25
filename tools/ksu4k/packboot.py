# -*- coding: utf-8 -*-
"""pack-boot-img：把新的内核 Image 换进 boot.img（header v0），重算 id。"""

import os

from . import bootimg
from .errors import KsuError, read_bytes


def run(boot, kernel_path, out):
    data = read_bytes(boot, "boot.img")
    hdr = bootimg.parse_header(data)
    old_kernel, ramdisk, second = bootimg.slice_segments(data, hdr)

    kernel = read_bytes(kernel_path, "内核 Image")
    if not kernel:
        raise KsuError("内核 Image 是空的：%s" % kernel_path)
    if b"Linux version" not in kernel[:65536]:
        print("!! 警告：这个文件开头没有 Linux version 字符串，确认它真的是解压后的 Image（不是 Image.gz）")

    img = bootimg.build_v0_image(data, hdr, kernel, ramdisk, second)
    outdir = os.path.dirname(os.path.abspath(out))
    if outdir:
        os.makedirs(outdir, exist_ok=True)
    with open(out, "wb") as f:
        f.write(img)

    new_id = bootimg.compute_id(kernel, ramdisk, second, hdr.page_size)
    print("kernel         : %d -> %d 字节" % (len(old_kernel), len(kernel)))
    print("ramdisk        : %d 字节（未改动）" % len(ramdisk))
    print("新 id          : %s" % new_id.hex())
    print("输出           : %s (%d 字节)" % (out, len(img)))
    if len(img) > len(data):
        print("提示：输出比原镜像大 %d 字节；刷之前确认目标分区容量够" % (len(img) - len(data)))
    return 0
