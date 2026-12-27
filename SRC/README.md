# SRC

KSU4K 的源码不是一份独立工程，而是「上游 KernelSU + 一组补丁」。这样上游更新时不用重新 maintain 一份巨树。

## 一键还原完整源码

```sh
./SRC/build-src.sh            # 默认输出到 ./KSU4K-src
./SRC/build-src.sh ~/ksu4k   # 或自己指定目录
```

脚本做的事：克隆 `tiann/KernelSU` → `git checkout $(head -1 UPSTREAM.txt)` → 调 `scripts/apply-patches.sh`，按 `patches/series` 的顺序应用全部补丁。

## 补丁对应关系

| 补丁 | 内容 |
|---|---|
| `01-new-files.patch` | 内核侧 4.x 适配新增文件（`compat4x/`、`rules_4x_stub.c` 等） |
| `02-modify.patch` | 内核侧 14 类 4.x 不兼容点修改 + 4 个链接期符号修复 |
| `03-manager-name-KSU4K.patch` | 管理器大标题改 KSU4K |
| `04a-manager-bootpatch-ui.patch` | 「Patch boot（4.x）」入口、路由、首页卡片 |
| `04b-manager-bootpatch-code.patch` | `BootImagePatcher.kt`（boot v0/v1/v2 解包重打包）+ 页面骨架 |
| `04c-manager-read-device-boot.patch` | 从本机 boot/init_boot 分区读镜像 |
| `04d-manager-direct-install.patch` | 「直接安装」写回分区 / 「修补」出文件 |
| `04e-manager-split-patch-install.patch` | 页面拆成「① 修补 / ② 直接安装」两个入口 |
| `04f-manager-own-entry-and-updates.patch` | 首页「不支持：4.x 内核」卡片直接进修补流程（删掉另加的入口卡）；版本号改读 `VERSION`；在线更新检查指向自家 Release |

应用顺序以 `patches/series` 为准（单一来源），脚本和 workflow 都从那里读。

## 编译

```sh
cd KSU4K-src
# arm64 内核（需自己机型的 defconfig）
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- O=out <defconfig> Image
# 管理器
cd manager && ./gradlew assembleDebug
```

上游版本固定为 `339c2ac700e71ed2f33067dab137fc5a74b56725`，换版本需要重新校准 `02-modify.patch`。

## 许可证

GPL-2.0。改编自 KernelSU（GPL-2.0），内核模块必须 GPL-2.0 才能进 Linux。
