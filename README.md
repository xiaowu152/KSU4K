# KSU4K

给 4.x 老内核（4.4 ~ 4.19）用的 KernelSU，基于 [tiann/KernelSU](https://github.com/tiann/KernelSU) 最新 main。

许可证 **GPL-2.0**（强传染，跟 Linux 内核、上游 KernelSU 一致）。

## 怎么用

就三步，没别的。

1. 打开 KSU4K。
2. 把手机的 `boot.img` 或者 `init_boot.img` 丢进去。
   备份出来的那个文件就行，`boot_a` / `boot_b` / `init_boot_a` / `init_boot_b` 都可以。
3. 再选一个 KSU4K 编出来的内核 `Image`，点 **修补**。
4. 出一个新的 boot 镜像，用 fastboot 刷回去。

手机上已经有 root 的话更省事：直接点 **直接安装**，它自己把分区读出来、换掉内核、再写回去，重启完事。

## 编译

```sh
# 完整源码树（上游 + 补丁）一键还原
./SRC/build-src.sh
```

管理器 APK 由 GitHub Actions 自动构建，见 `.github/workflows/`。

## 目录

- `patches/` — 内核侧 4.x 适配 + 管理器改动的全部补丁
- `SRC/` — 源码说明与一键重建脚本
- `.github/workflows/` — 内核 arm64、管理器 APK、Release、许可证 四条流水线
