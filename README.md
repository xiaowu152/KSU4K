# KSU4K

给 4.x 老内核（4.4 ~ 4.19）用的 KernelSU，基于 [tiann/KernelSU](https://github.com/tiann/KernelSU) 的最新 main。

许可证 **GPL-2.0**（强传染，跟 Linux 内核、上游 KernelSU 一致）。完整源码在 `SRC/src/`。

## 两种用法

### A. 修补 —— 给还没 root 的机器

1. 选你备份出来的 `boot.img` 或 `init_boot.img`（`boot_a` / `boot_b` / `init_boot_a` / `init_boot_b` 都行）
2. 选 KSU4K 编出来的内核 `Image`
3. 点 **修补**，得到一个改过内核的新 boot 镜像
4. `fastboot flash boot 那个新镜像`，重启

### B. 直接安装 —— 给已经有 root 的机器

1. 只选一个内核 `Image`
2. 点 **直接安装**，它自己读本机 boot 分区、换内核、写回，不需要你提供任何 boot 文件
3. 重启生效

两条路的区别就一句话：**修补要你提供 boot 文件，直接安装不用**。

## 跟随上游

不锁死版本。`sync-upstream` 每天 UTC 20:00 拉一次上游 main，用 `git apply -3` 把全部补丁 3-way 重打：

- 打得过 → 重建 `SRC/src/`、更新 `UPSTREAM.txt`、自动提交
- 打不过 → 不改代码，开 issue 指到具体冲突补丁

当前基线写在 `UPSTREAM.txt`。

## 目录

- `SRC/src/` — 已打完全部补丁的完整源码树
- `patches/` — 补丁本体
- `UPSTREAM.txt` — 当前跟随的上游 commit
- `.github/workflows/` — 内核 arm64、管理器 APK、Release、源码同步、许可证
