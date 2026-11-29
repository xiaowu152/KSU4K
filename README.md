# KSU4K

基于 [tiann/KernelSU](https://github.com/tiann/KernelSU) 上游 main（`339c2ac`）+ 4.x 适配补丁，为 Linux 4.x（4.9 / 4.14 / 4.19）内核重新打通 KernelSU。

上游从 v1.0 起放弃 non-GKI，卡点不是缺几个头文件，而是 **SELinux policydb 在 4.x→5.x 被整体重写过**（avtab 从 `flex_array` 改数组、`filename_trans` 换布局、`_with_policy` 族 API 全缺）。所以本项目分两层：

- **能补的**：14 类 API/字段/头文件差异，逐个条件编译抹平
- **不能补的**：SELinux policy 注入与 `selinux_hide`，直接关闭（称为 T3 档）

## 已实测通过的部分

linux-4.19.325 / x86_64 / QEMU 真实启动：

```
[ 1.973278] KernelSU: welcome to KernelSU version 16, package name me.weishu.kernelsu
[ 2.188935] KernelSU: ksu4k: lsm_hook 4.x stub 已加载
[ 2.201137] KernelSU: reboot kprobe registered successfully
[ 2.236776] KernelSU: registered syscall hook for nr=117 / 59 / 322 / 262 / 269
[ 2.241114] KernelSU: patch syscall 0, 0xffffffffa33aed10 -> 0xffffffffa39a96a0
[ 2.241731] KernelSU: patch syscall 5, 0xffffffffa33b4790 -> 0xffffffffa39a9440
```

最后两行说明 sys_call_table 真的被改了，不是“编过就算”。

## 能力边界

| 能力 | 4.x (T3) | 5.x 上游 |
|---|---|---|
| `su` 提权 / uid 授权 / ksud | ✅ | ✅ |
| ioctl 接口全集 | ✅ | ✅ |
| SELinux policy 注入 | ❌ 跳过 | ✅ |
| `selinux_hide` | ❌ 空实现 | ✅ |
| 管理器重装自动续授权 | 降级为启动扫一次 | ✅ |
| `io_uring` 的 iopoll 转发 | ❌ 5.1 才有 | ✅ |
| mount namespace 的 MS_PRIVATE 设置 | ❌ 4.x 无导出接口 | ✅ |

## 目录

- `patches/01-new-files.patch`：新增的 4.x 后端与兼容头（12 个文件）
- `patches/02-modify.patch`：上游文件的 10 处条件编译
- `.github/workflows/build-ksu4k-arm64.yml`：云端交叉编译（arm64 / x86_64，4.9.337 / 4.14.336 / 4.19.325）

两段补丁必须按顺序打到干净的 `339c2ac`：

```bash
git init ksu && cd ksu
git remote add origin https://github.com/tiann/KernelSU.git
git fetch --depth 1 origin 339c2ac700e71ed2f33067dab137fc5a74b56725
git checkout FETCH_HEAD
git apply -p1 ../patches/01-new-files.patch
git apply -p1 ../patches/02-modify.patch
```

## 怎么用

1. Actions 页面点 **Run workflow**，选内核版本与架构，跑完下载 `out-Image`。
2. 取你机器的 boot.img：`adb shell su -c 'dd if=/dev/block/bootdevice/by-name/boot of=/sdcard/boot.img'`
3. 用 `scripts/pack-boot-img.sh`（在 KSU4K-v2.x 发行包里）把 Image 塞回去：

```bash
bash scripts/pack-boot-img.sh --boot boot.img --kernel Image
fastboot flash boot boot.ksu4k.img
fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img
```

> **vbmeta 那条不做，改完 boot 会卡 bootloader。**

## 已知未覆盖

- 完整 Android 用户态（管理器 APK 授权、su 提权链路）未在模拟器跑过，需真机验证。
- 模拟器内核不可替换，能换 boot.img 内核的只有真机。
- `seccomp_filter_release` 在 4.19 未进 kallsyms，fake task 的 filter 不释放（轻微引用计数泄漏）。
