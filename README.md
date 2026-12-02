# KSU4K

给 4.x 老内核（4.4 ~ 4.19）用的 KernelSU，基于 [tiann/KernelSU](https://github.com/tiann/KernelSU) 的**最新 main**。

许可证 **GPL-2.0**（强传染，跟 Linux 内核、上游 KernelSU 一致）。完整源码在 `SRC/src/`。

## 怎么用

就三步，没别的。

1. 打开 KSU4K。
2. 把手机的 `boot.img` 或者 `init_boot.img` 丢进去。
   备份出来的那个文件就行，`boot_a` / `boot_b` / `init_boot_a` / `init_boot_b` 都可以。
3. 再选一个 KSU4K 编出来的内核 `Image`，点 **修补**。
4. 出一个新的 boot 镜像，用 fastboot 刷回去。

手机上已经有 root 的话更省事：直接点 **直接安装**，它自己把分区读出来、换掉内核、再写回去，重启完事。

## 跟随上游

不锁死版本。`sync-upstream` 每天 UTC 20:00 拉一次上游 main，用 `git apply -3` 把全部补丁 3-way 重打：

- 打得过 → 重建 `SRC/src/`、更新 `UPSTREAM.txt`、自动提交
- 打不过 → **不改代码**，开一个 issue 指到具体冲突补丁，人工 rebase 后再继续

当前基线写在 `UPSTREAM.txt`。

## 目录

- `SRC/src/` — 已打完全部补丁的完整源码树（可直接编译）
- `patches/` — 补丁本体
- `UPSTREAM.txt` — 当前跟随的上游 commit
- `.github/workflows/` — 内核 arm64、管理器 APK、Release、源码同步、许可证
