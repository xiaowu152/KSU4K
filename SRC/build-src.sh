#!/usr/bin/env bash
# 把「上游 KernelSU + KSU4K 补丁」还原成完整可编译的源码树。
# 用法： ./SRC/build-src.sh [输出目录]
# 补丁清单来自 patches/series，应用逻辑在 scripts/apply-patches.sh。
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$PWD/KSU4K-src}
UPSTREAM=$(head -1 "$ROOT/UPSTREAM.txt" 2>/dev/null | tr -d '[:space:]' || true)
UPSTREAM=${UPSTREAM:-339c2ac700e71ed2f33067dab137fc5a74b56725}

rm -rf "$OUT"
git clone https://github.com/tiann/KernelSU.git "$OUT"
cd "$OUT"
git checkout "$UPSTREAM"

bash "$ROOT/scripts/apply-patches.sh" "$OUT"

echo "源码树就绪：$OUT（基线 $UPSTREAM）"
echo "内核：cd $OUT && make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- O=out <你的 defconfig>"
echo "管理器：cd $OUT/manager && ./gradlew assembleDebug"