# -*- coding: utf-8 -*-
"""统一的错误类型。CLI 捕获它，打印中文提示并以退出码 2 结束。"""


class KsuError(Exception):
    """KSU4K 工具链里所有可预期的错误。"""


# 旧名字，保留兼容（外部脚本可能捕获过 PatcherError）
PatcherError = KsuError


def read_bytes(path, what="文件"):
    """读二进制文件，失败时抛出带路径的 KsuError。"""
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        raise KsuError("读不了%s %s：%s" % (what, path, e.strerror or e))
