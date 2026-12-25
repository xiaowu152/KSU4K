# LKM 模式：不重编内核，把 .ko 打进 boot.img

KSU4K 常规路子是"打补丁 → 重编 Image → 刷内核"。这条路要求你有设备的内核源码、能编出 arm64 Image，很多人卡在这。

LKM 模式换一条：**内核不动**，只把 `ksu.ko` 塞进 boot.img 的 ramdisk，由 init 在启动阶段加载。

仓库里有反、正两个方向：`tools/lkm-patcher.py` 是 ko → boot.img，`tools/boot-to-ko.py` 是 boot.img → ko。实现都在 `tools/ksu4k/` 包里（`patcher.py` / `boot2ko.py` / `bootimg.py` / `cpio.py`），这两个文件只是薄入口，另有 `tools/pack-boot-img.py`（Image → boot.img，见文末）。

## 这个工具干什么、不干什么

它只做三件事：**校验 ko → 注入 ramdisk → 重打包 boot.img 并重算 header id**。

它**不替你编 ko**。`ksu.ko` 必须用目标机型的内核源码编出来，别人编的包你用了大概率加载失败。工具是通用的，ko 是机型的。

## 三条硬前提（缺一条就别折腾）

1. **vermagic 逐字符一致**。`strings ksu.ko | grep vermagic` 要和设备 `uname -r` 对得上，包括 `SMP preempt mod_unload modversions` 这些标志位。差一个字符内核就拒绝。
2. **`CONFIG_MODVERSIONS` 的符号 CRC 对得上**。开了这个配置，ko 必须在目标内核的 `Module.symvers` 环境下编，否则 `disagrees about version of symbol`。
3. **`CONFIG_MODULE_SIG_FORCE` 没开**。开了强制签名，未签名模块一律拒载，这条路直接死。

前两条用 `probe-lkm.sh` 可以先探一遍设备的底。

## 用法

```bash
# 先看镜像长什么样，顺带校验 header id 有没有被改过
python3 tools/lkm-patcher.py boot.img --inspect

# 只解 ramdisk，看看里面有什么（确认 init.rc 在哪、有没有 insmod）
python3 tools/lkm-patcher.py boot.img --unpack ./rd

# 注入并重打包
python3 tools/lkm-patcher.py boot.img boot-lkm.img \
    --ko ksu.ko \
    --uname-r 4.19.325-g9f2c1a
```

常用附加参数：

- `--ksud <文件>`：顺带把用户态 `ksud` 塞进 `/ksu4k/ksud`（权限 0755）。
- `--rc <文件>`：用你自己的 rc 片段，代替默认生成的那段。注意自定义 rc 是独立文件，要你自己在 init.rc 里 `import`。
- `--force`：vermagic 不匹配也硬上。**不建议**，除非你清楚自己在干什么。

刷之前建议先 `--inspect` 一下输出镜像，确认 `id 一致 : 是`。

## 它会自动挑加载时机

不写死，看你的 ramdisk 里有什么：

| ramdisk 里有 | 加载时机 | 用的命令 |
|---|---|---|
| `sbin/insmod` 或 `bin/insmod` | `on early-init` | `/sbin/insmod /ksu4k/ksu.ko` |
| 没有 insmod | `on post-fs-data` | `/system/bin/insmod /ksu4k/ksu.ko` |

early-init 是首选——那时 `/system` 还没挂载，`insmod` 只能在 ramdisk 里找。4.x 老机器的 ramdisk 通常有 `/sbin`，但不一定有 `insmod`，所以退到 post-fs-data，此时 `/system` 已挂载。

加载指令默认**追加到 `init.rc` 末尾**，不是丢个独立文件等你去 import。init 允许多个同名 action，追加的 `on early-init` 会跟原有的依次执行。

## 反方向：从一个 boot.img 拿到 ko

`tools/boot-to-ko.py` 是相反的方向 —— 输入一个 boot.img，输出 ko。

```bash
python3 tools/boot-to-ko.py boot.img -o out/
```

它会做两件完全不同的事，取决于镜像里有没有 ko：

**镜像的 ramdisk 里已经有 ko**（比如别人做过 LKM 的镜像，或者厂商内置了模块）
→ 直接提取到 `out/`，打印每个 ko 的 vermagic，再和内核 Image 里扫到的 `Linux version` 对一遍。对不上会明确告诉你"这个 ko 加载不进这台机器"，退出码 3。

**镜像里没有 ko**
→ 不会假装能变出来。它输出一份编译配方到 `out/build-recipe/`：`vermagic.txt`（目标版本串）、`build.sh`（一键编译脚本）、`README.txt`（前提清单）。

为什么第二种只能给配方：boot.img 里只有 header、Image、ramdisk。内核源码、`Module.symvers`、编译产物都不在里面。**ko 是从源码编出来的，不存在"从 boot.img 反推"这回事**，谁说能谁就是在骗人。

`--recipe` 强制只要配方（即使镜像里本来就有 ko，也只看不提取）；`--extract` 强制只提取（镜像里没有 ko 时退出码非 0）。

顺带一提，它读 header 比注入器宽：v0、v1、v2 都能解析（只读，不重打包，所以没有注入器那条 v0 限制）。

## 已知限制（照实说）

- **注入器只支持 header v0**。v1/v2 布局不同（多了 recovery_dtbo、dtb 偏移也变），硬做会产出刷了开不了机的包，所以直接报错拒绝。注意 `boot-to-ko.py` 那边是只读解析，v1/v2 都能读 —— 两个工具的边界不一样，别混。`pack-boot-img.py` 同样只支持 v0。
- **压缩只认 gzip / 未压缩**（纯 Python），lz4、lzma 要调系统命令（`lz4`、`xz`）；本机没装就报错退出。lzma 按 `FORMAT_ALONE`（.lzma）处理，不是 .xz 容器。
- **没在真机上验证过**。全部测试都跑在自造样本镜像上（`tools/selftest.py` 可复现，22 项），字节层面全对：内核段 sha256 不变、注入的 ko 内容一致、header id 重算后自洽、提取出来的 ko 与原文件逐字节相同。但"字节对"和"能开机"是两件事。
- **boot-to-ko.py 的配方不是 ko**。它只告诉你该编成什么样，`build.sh` 得你自己配上内核源码去跑。
- **boot.img 有 AVB 校验的机器**要额外处理，否则改了镜像过不了 verified boot。这个工具不管。

## 出问题往哪看

- 加载失败看 `dmesg | grep -i ksu`，`invalid module format` 就是 vermagic 或 CRC 不对。
- `init: cannot execve` 说明 insmod 路径写错了，用 `--unpack` 检查 ramdisk 里到底有没有。
- 卡开机先刷回原 boot.img，别硬试。

## 附：pack-boot-img（Image → boot.img）

和 LKM 无关，但共用一个 bootimg 模块：把新的内核 `Image` 换进 boot.img 的 kernel 段（只在 PC 上换，不碰设备分区），重算 header id。

```bash
python3 tools/pack-boot-img.py --boot boot.img --kernel arch/arm64/boot/Image --out boot.ksu4k.img
```

只支持 header v0，v1/v2 拒绝。CI 的 `build-ksu4k-arm64.yml` 里传入 `boot_img_url` 时就是调它产出可刷包。

## 工具链结构（tools/）

```
tools/
├── ksu4k/                 实现包（纯标准库）
│   ├── __init__.py        包版本与说明
│   ├── errors.py          KsuError / PatcherError（兼容别名）、read_bytes
│   ├── bootimg.py         header v0/v1/v2 解析、v0 重打包、id 重算
│   ├── compression.py     ramdisk 压缩格式识别与解压/压缩
│   ├── cpio.py            cpio newc 读写
│   ├── vermagic.py        .ko vermagic / 内核版本串
│   ├── patcher.py         ko → boot.img（lkm-patcher 的实现）
│   ├── boot2ko.py         boot.img → ko / 配方（boot-to-ko 的实现）
│   ├── packboot.py        Image → boot.img（pack-boot-img 的实现）
│   └── cli.py             三个命令行入口
├── lkm-patcher.py         薄入口
├── boot-to-ko.py          薄入口
├── pack-boot-img.py       薄入口
└── selftest.py            22 项自测
```
