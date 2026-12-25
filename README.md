# KSU4K

给 4.x 老内核（4.4 ~ 4.19）用的 KernelSU，基于 [tiann/KernelSU](https://github.com/tiann/KernelSU) 的最新 main。

名字里的 **4K** 念作 *four kernel*：4 指 4.x 内核版本线，K 指 Kernel。不是 4K 分辨率。

许可证 **GPL-2.0**（强传染，跟 Linux 内核、上游 KernelSU 一致）。完整源码在 `SRC/src/`。

## 三种用法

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

### C. LKM —— 内核一个字节都不动

A 和 B 都要求你先把 Image 编出来。如果你能编出 `ksu.ko` 但又不想重编内核，走这条：把 ko 塞进 boot.img 的 ramdisk，由 init 在启动阶段加载。

```bash
python3 tools/lkm-patcher.py boot.img boot-lkm.img --ko ksu.ko --uname-r "$(adb shell uname -r)"
```

工具只负责**打包和校验**，不替你编 ko。硬前提是 vermagic 逐字符一致、没开 `CONFIG_MODULE_SIG_FORCE`。细节、限制、出问题怎么查都在 [`docs/LKM.md`](docs/LKM.md)；想先确认工具本身没毛病，跑 `python3 tools/selftest.py`。

反过来也行：`python3 tools/boot-to-ko.py boot.img -o out/` —— 从镜像里把现成的 ko 提取出来，或者（镜像里没有 ko 时）出一份编译配方。它读 v0/v1/v2 都行。

编出了新的内核 Image、只想把它换进 boot.img（不碰设备分区）：`python3 tools/pack-boot-img.py --boot boot.img --kernel Image --out boot.ksu4k.img`，v0 only。

## 原理

### 1. 为什么 KernelSU 进不了 4.x

上游 KernelSU 的两条路都不是给老内核准备的。

第一条是 **GKI 路**：5.10 以后的通用内核镜像（GKI）把内核和厂商模块拆开，KernelSU 把自己编译成一个 LKM（可加载内核模块），塞进 `vendor_boot` 的 ramdisk 里，开机时 insmod，内核本体一个字节都不动。这条路能走，是因为 GKI 内核导出了足够的符号，而且 ramdisk 是可写的。

第二条是 **运行时 patch 路**：`hook/arm64/patch_memory.c` 直接改写内核代码段。它依赖 `copy_to_kernel_nofault`、`pmd_leaf`、`puddle_leaf`、`dcache_clean_inval_poc` 这些 API —— 全是 5.x 才有的。4.x 一个都没有。

更致命的是：上游把 `security_add_hooks` 那条静态注册路径删干净了。4.x 又没有 GKI，也没有厂商签名的 LKM，于是它既没法“静态注册 hook”，也没法“运行时改代码”，两头堵死。这就是 4.x 跑不起来的真正根因，不是某个函数名对不上那么简单。

### 2. `security_hook_list` 的差异（最容易踩的坑）

hook 的载体结构在两个年代长得不一样：

```
4.14 / 4.19      5.x 以上
list_head         hlist_node
fallthrough       do
capget             cap_capget
```

成员名也不一样：4.x 叫 `capget`，5.x 叫 `cap_capget`。你以为只是改个名字，实际上链表节点类型从 `hlist_node` 变成了 `list_head`，链表的遍历方式、插入函数、删除函数全不同。这就是很多“看起来只差一点点”的移植工作会默默死在这里的原因。

KSU4K 的做法是把这一层用 `compat4x/` 包起来：统一的注册/注销入口，内部按 `LINUX_VERSION_CODE` 分支走 `hlist` 或 `list`，上层代码不感知。

### 3. 十四类不兼容点，逐个用真实编译错误打到

所有修改都不是拍脑袋写的，每一条都来自一次真实的 `EXIT=2`。

| # | 位置 | 问题 | 处理 |
|---|---|---|---|
| 1 | `core/init.c` | `MODULE_IMPORT_NS`（5.10 引入） | 空宏 |
| 2 | `feature/sucompat.c` | `linux/pgtable.h` 不存在（5.0 才拆出来） | 转发到 `asm/pgtable.h` |
| 3 | 全局 | `untagged_addr` 不存在 | 恒等宏 |
| 4 | `hook/syscall_event_bridge.c` | `__nocfi` ×21、`fallthrough` ×7 | 空宏 |
| 5 | `infra/file_wrapper.c` | `file_operations.iopoll`（5.1） | `>=5.1` 条件编译 |
| 6 | 同上 | `REMAP_FILE_DEDUP` / `remap_file_range`（5.0） | 4.x 用 `dedupe_file_range` |
| 7 | `security_inode_init_security_anon`（5.10） | 不存在 | `>=5.10` 条件 |
| 8 | `infra/su_mount_ns.c` | `uapi/linux/mount.h` 不存在 | 转发到 `uapi/linux/fs.h` |
| 9 | `manager/pkg_observer.c` | `TWA_RESUME` + `handle_inode_event`（4.x 叫 `handle_event`） | 降级为启动时扫一次 |
| 10 | `policy/allowlist.c` | `TWA_RESUME`、缺 `put_task_struct` 头 | 宏 + 补头 |
| 11 | `policy/app_profile.c` | `seccomp.filter_count`（5.9） | `>=5.9` 条件 |
| 12 | `runtime/ksud_integration.c` | `copy_{to,from}_user_nofault`（5.8） | `probe_kernel_read/write` |
| 13 | `selinux/*.c` | 缺 `selinux_inode()` / `selinux_cred()` | 内联访问 `i_security` / `cred->security` |
| 14 | `selinux/sepolicy.c` | `avtab` 的 `flex_array` 与数组布局、`filename_trans_key` 布局、`policydb_filenametr_search` 缺失 | **不可 shim，整段剥离**，`rules_4x_stub.c` 返回 `-EOPNOTSUPP` |

第 14 条是唯一放弃自动适配的地方：SELinux 策略库的内部数据结构在 4.x 和 5.x 之间差异太大，硬 shim 只会得到一堆“能编过、一跑就挂”的代码。KSU4K 选择诚实地不提供这项能力。

### 4. 链接期的四个 undefined symbol

编译过了不等于能链接上。当时卡出四个：

- `path_umount`（5.9 才有）→ 改用 `kern_unmount(path->mnt)`
- `path_mount`（5.2 才有）→ 没有等价物，跳过并 `pr_info_once` 记一笔
- `seccomp_filter_release`（4.x 没进 kallsyms）→ 运行时用 `find_kernel_symbol_exact` 取函数指针，取不到就 no-op
- `handle_sepolicy` → 指向 `rules_4x_stub.c` 的空实现

其中 `seccomp_filter_release` 尤其典型：它确实存在于 4.x 内核里，只是没导出。所以不能链接期解决，只能在运行时去 kallsyms 里掏。

### 5. boot.img 到底是个什么东西

很多人以为 boot.img 就是一个“包壳”，拆了就只剩内核。不是。

```
header（v0 / v1 / v2）
  ├─ kernel_size / kernel_offset
  ├─ ramdisk_size / ramdisk_offset
  ├─ second_size / second_offset
  ├─ tags_addr / page_size / header_version
  └─ cmdline（设备节点、androidboot.* 全在这里）
kernel
ramdisk      ← Android 的 first-stage init 在这里
second
[dtb]        ← v2 才有
```

两个关键点：

1. **`page_size` 各机型不同**（2048、4096 都有），靠猜一定会错。所以 KSU4K 从不猜 —— 要么从你给的 boot.img 里读，要么从本机分区里读。
2. **ramdisk 里是 Android 的 first-stage init**。你只给一个裸 `Image`，内核就算跑起来了也没人挂 /system 和 /vendor，直接 panic。所以“任意 Image 直接变 boot.img”在 Android 上物理上不成立。

### 6. 重打包时 id 为什么必须重算

header 里有一个 `id` 字段（32 字节），是 `kernel + ramdisk + second + [dtb]` 四段拼起来做 SHA-1 得到的。bootloader 会验这个值。你换了 kernel 段不重算 id，刷上去轻则拒启，重则直接进 fastboot。

KSU4K 的 `BootImagePatcher.kt` 按 AOSP `update_sha` 的算法重算：按 `page_size` 对四段分别补齐、拼接、SHA-1、回写 header。

### 7. 直接安装到底做了什么

一句话：读、换、写。

1. `dd` 从 `/dev/block/by-name/boot`（或 `init_boot`、`bootdevice/by-name/boot`）把真镜像读到 App 缓存
2. 校验头 8 字节是不是 `ANDROID!`，不是就说明这个分区不是 boot
3. 把你选的 `Image` 替进去，重算 id，写出新镜像
4. `blockdev --getsize64` 拿分区容量，**补丁后超过容量就拒绝写**（宁可失败也不变砖）
5. `dd bs=4096 conv=fsync` 写回同一分区
6. 提示重启；开不了机就进 fastboot 刷回原镜像

第 4 步是整套流程里最容易出事的地方：内核变大、分区不够，`dd` 会静默截断，结果是刷了个残缺的 boot。所以宁可不写。

### 8. 签名是怎么管的

内核里写死了 `KSU_PACKAGE_NAME` 和 `KSU_EXPECTED_HASH`，用来确认“调用我的管理器是官方那个”。所以管理器的包名和签名证书，必须和编内核时传进去的值一致，否则会报“管理器签名不匹配”。

KSU4K 的做法：

- 包名 `org.xiaowu152.ksu4k`，避开原版 `me.weishu.kernelsu`，两者可以共存，不会互相顶掉
- 签名用项目自己的证书，**私钥只存在 GitHub Secrets**（`KSU4K_KEYSTORE_B64` / `KSU4K_KEYSTORE_PASS`），仓库里一个 keystore 都没有
- CI 签名前先算 keystore 证书指纹，如果等于旧指纹（`C6BE2CDE…D735`）就直接报错拒绝签 —— 那张证书曾经明文提交进仓库，已经泄露，作废了
- 当前有效证书 SHA-256：`F73DE64FB5C8C08B94DED02AE7E9C47939155DB5A493B6980425B9F17B98669A`，见 `SIGNING.txt`

编内核时要跟上面完全对齐：

```
make KSU_PACKAGE_NAME=org.xiaowu152.ksu4k \
     KSU_EXPECTED_HASH=F73DE64FB5C8C08B94DED02AE7E9C47939155DB5A493B6980425B9F17B98669A
```

另外，管理器里内置了一道运行时检查：启动时读自己的签名证书，如果发现用的是旧那张已吊销的证书，界面顶部直接挂一条红横幅——**“此证书已被吊销（C6BE2CDE…D735），此管理器可能是伪造的”**。因为旧私钥已经公开，任何人都能签出看起来一样的包，只能靠这条横幅提醒你换真包。

最后提醒一点：这里的“签名”有两层意思，别搞混。APK 签名证明包没被换过，由 CI 用一把连作者本人都拿不到的私钥完成；commit 签名证明提交没被改过，由作者亲手敲。前者防伪造，后者防健忘，两者都不防手滑。

## 常见问题

**Q：为什么不直接发一个能刷的 zip？**
A：因为不知道你是什么机型、什么分区表、什么 `page_size`。发一个通用 zip 出去，出事的是你，不是发的人。

**Q：为什么叫 4K？是因为支持 4K 视频吗？**
A：不是。4K 是 *four kernel* 缩写：4 指 4.x 内核版本线，K 指 Kernel。连起来就是“给 4.x 内核用的那一个”。念出来确实跟分辨率那个 4K 一模一样，但一个是内核，一个是像素。

**Q：为什么不支持 4.4 以下？**
A：4.4 以下的 `security_hook_list` 连 `capget` 都没有，那不是移植，是考古。

**Q：为什么不干脆写一个 shell 脚本把全部事情干完？**
A：因为它最后一定会长成一个 300 行的 shell 脚本，而 300 行的 shell 脚本已经不算工具了，算一种生活状态。

**Q：这个项目什么时候算完成？**
A：当 `sync-upstream` 某天不再报冲突的时候。作者对此持谨慎乐观——主要是谨慎。

**Q：这份 README 为什么这么长？**
A：因为把“为什么不能给你一个通用 zip”讲清楚，比给你一个通用 zip 难，也更有用。

**Q：刷完开不了机怎么办？**
A：`fastboot flash boot 你备份的原镜像`。备份这一步在“修补”里已经加粗强调过。

**Q：LKM 模式和修补模式选哪个？**
A：能编出 Image 就用修补，那是主路。只能编出 ko、或者不想碰内核本体，就用 LKM。两者都是拿到同一个 boot.img 去刷，区别只是里头换的是 Image 还是一个 ramdisk 里的 ko。

**Q：那支持 4.20 内核吗？**
A：Linux 没有 4.20。4.19 之后它直接改名叫 5.0 了。所以 4.x 的天花板是版本号自己跳过去的，不是我们挑的。

**Q：编译要多久？**
A：取决于你的机器。2 核 4G 的话，你可以先去泡杯咖啡、洗个澡，回来刚好赶上它报错。

**Q：能不能在我手机上跑？**
A：能，前提是：4.x 内核、能解锁 bootloader、愿意承担刷砖风险。三条缺一条，你需要的就不是这个项目，是耐心。

## 已知限制

- 内核 arm64 Image 还在修 `register_trace_prio_sys_enter`（5.x 才有）和 `flask.h` 路径（4.x 在 `security/selinux/` 而非 `include/`）
- 端到端实测只在 x86_64 4.19.325 上跑过 QEMU 冒烟，没跑过完整 Android —— 没有 `/dev/kvm`，2 核 4G 的机器上跑不了真机内核替换
- LKM 注入器只支持 header v0（4.x 老机绝大多数是 v0）；v1/v2 直接拒绝，不做半成品
- `canary` 分支跟上游最新 main 时，Gradle 编译会挂；固定基线 `339c2ac` 能编过。也就是说上游最新代码和 04x 管理器补丁的语义有冲突，还没逐条对齐

## 跟随上游

不锁死版本。两条线：

- `sync-upstream`（main）——每天北京时间 08:00 拉一次上游 main，用 `git apply -3` 把全部补丁 3-way 重打。打得过就重建 `SRC/src/`、推进 `UPSTREAM.txt`、自动提交；打不过就不改代码，开 issue 指到具体冲突的补丁
- `build-canary`（canary 分支）——同样的 3-way 流程，但**始终跟上游最新 main**，每次跑成覆盖一个滚动 pre-release，专收新功能和不稳定实验

## 目录

- `SRC/src/` — 已打完全部补丁的完整源码树
- `patches/` — 补丁本体；`patches/series` 是应用顺序的**唯一来源**，脚本和 CI 都读它
- `scripts/` — `apply-patches.sh`（按 series 打补丁）、`rename-package.sh`（改包名）、`add-revoked-banner.sh`（注入吊销横幅）
- `tools/` — 三个薄入口 `lkm-patcher.py`（ko → boot.img，注入）、`boot-to-ko.py`（boot.img → ko，提取或出配方）、`pack-boot-img.py`（Image → boot.img）；实现全在 `tools/ksu4k/` 包里（bootimg / cpio / compression / vermagic / patcher / boot2ko / packboot / cli）；`selftest.py`（自测 22 项，不需真机）
- `docs/LKM.md` — LKM 模式的前提、用法、加载时机、已知限制、工具链结构
- `SIGNING.txt` — 当前证书指纹与已吊销证书记录
- `UPSTREAM.txt` — 当前跟随的上游 commit
- `.github/workflows/` — 内核 arm64、管理器 APK、Release、源码同步、canary、许可证、工具自测

## 关于作者

本项目的作者是一名在 4.x 内核上花掉了远超必要时间的人。他目前的立场如下：

- 任何“应该能编过”的东西，都值得再跑一遍 CI；
- 任何“应该能跑”的东西，都需要在真机上验证，否则只能叫猜测；
- 任何“来不及了先提交”的时刻，都值得先停下来备份一次 boot；
- 任何“就改一行”的改动，都值得先看一眼 `git diff`，因为通常不止一行；
- `--force` 这个开关写是写了，但每用它一次，都该先回答自己一句：我凭什么确定它没事。

如果这份文档读起来有点不正常，那是因为写它的时候，屏幕上正有一个进度条在转，而作者就坐在那儿盯着它转。

如果你一路读到了这里，恭喜。你已经读完了比 `patches/` 里任何一个 diff 都长的东西。

## 参考资料

1. AOSP. *Boot Image Header v0 / v1 / v2*. `system/tools/mkbootimg/include/bootimg/bootimg.h`.
2. Linux Kernel. *Documentation/security/lsm.rst*. 4.x 分支.
3. topjohnwu. *Magisk / magiskboot 源码*. GitHub.
4. Rick Astley. *Never Gonna Give You Up*. RCA Records, 1987. [官方 MV](https://www.bilibili.com/video/BV1GJ411x7h7).
5. IETF. *RFC 2324: Hyper Text Coffee Pot Control Protocol (HTCPCP/1.0)*. 1998. [rfc-editor.org](https://www.rfc-editor.org/rfc/rfc2324)
6. Waitzman, D. *RFC 1149: A Standard for the Transmission of IP Datagrams on Avian Carriers*. 1990. [rfc-editor.org](https://www.rfc-editor.org/rfc/rfc1149)
7. Munroe, R. *xkcd #2347: Dependency*. 2020. [xkcd.com](https://xkcd.com/2347/)
8. IETF. *RFC 1925: The Twelve Networking Truths*. 1996. [rfc-editor.org](https://www.rfc-editor.org/rfc/rfc1925)
9. IETF. *RFC 2549: IP over Avian Carriers with Quality of Service*. 1999. [rfc-editor.org](https://www.rfc-editor.org/rfc/rfc2549)
10. IETF. *RFC 2795: The Infinite Monkey Protocol Suite (IMPS)*. 2000. [rfc-editor.org](https://www.rfc-editor.org/rfc/rfc2795)

## 鸣谢

这个项目能起来，靠的是别人的东西。

- **[tiann（田维树）](https://github.com/tiann) 的 [KernelSU](https://github.com/tiann/KernelSU)**——整个项目的底座。内核侧的 susfs 思路、`sucompat` 的路径拦截、管理器工程、`ksud` 的架构，全部来自他。KSU4K 只是把它的 5.x 假设搬到 4.x 上去，一个字都不改的部分占绝大多数。没有他，这里什么也没有。
- **[5ec1cff](https://github.com/5ec1cff)（KernelSU-Next）**——只为 kernel 侧 4.x 适配的思路参考。
- **[topjohnwu](https://github.com/topjohnwu) 的 Magisk**——boot.img 重打包、`magiskboot` 那一套拆包思路、`update_sha` 的玩法，都是从它那里学来的。
- **Linux 内核社区**——4.x 到 5.x 的每一次 API 变更、每一个符号的导出与不导出，都是他们写在源代码里的。KSU4K 的“14 类不兼容点”不过是把他们的 churn（变更）逐行打了一遍标签。
- **豆包**——4.x 适配代码、`BootImagePatcher.kt`、五条 CI 流水线，以及那些坦白写在“已知限制”里的失败，都是它写的。写错的部分也记在它身上。

### 以下是本不该出现在鸣谢里、但确实要感谢的

- **Rick Astley**——唱《Never Gonna Give You Up》的那位。逐日定时跑的流水线每天早上把这首歌完整播放一遍，用最稳的方式提醒大家“永不放弃（构建）”。
- **那台没有 `/dev/kvm` 的 2 核 4G 云主机**——用它证明了“代码能编过”和“事情能跑通”是两个完全不同的概念。它没有骗人，是一开始以为它可以。
- **`boot.img` 的 header 定义**——AOSP 用三个版本的 header 结构体，教会了所有人一件事：同一个字段，可以有三个不同的偏移量，而且都叫 `kernel_size`。
- **`git reflog`**——在所有“刚才那步到底生没生效”的时刻，它是唯一能把事情查清楚的东西。
- **`/dev/null`**——整个项目里唯一一个从不拒绝你的地方。
- **`chmod 755`**——给一个文件权力，它就能跑起来。Linux 世界里最朴素的授权模型。
- **`make -j$(nproc)`**——在 2 核 4G 的机器上，它让“并行”这个词有了喜剧色彩。
- **`timeout`**——每条实验性命令都配一个。这不叫胆小，这叫给失败留一个体面的退出码。
- **那条从 08:00 跑到 08:03 的定时任务**——它证明了“每天都会跑”和“每天都能跑成”之间，还隔着三次重试。

以上人员、软件与产品均未参与本项目，也未同意被鸣谢。如有异议，请发 issue，会把它移到“已知限制”里。

## 许可证

GPL-2.0。改编自 KernelSU（GPL-2.0）。内核模块必须 GPL-2.0 才能进 Linux —— 这不是选择，是硬约束。
