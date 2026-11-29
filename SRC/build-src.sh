#!/usr/bin/env bash
# 把「上游 KernelSU + KSU4K 补丁」还原成完整可用于编译的源码树。
# 用法： ./SRC/build-src.sh [输出目录]
set -euo pipefail

UPSTREAM=339c2ac700e71ed2f33067dab137fc5a74b56725
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$PWD/KSU4K-src}

rm -rf "$OUT"
git clone https://github.com/tiann/KernelSU.git "$OUT"
cd "$OUT"
git checkout "$UPSTREAM"

for f in 01-new-files 02-modify \
         03-manager-name-KSU4K 04a-manager-bootpatch-ui 04b-manager-bootpatch-code \
         04c-manager-read-device-boot 04d-manager-direct-install ; do
  echo "apply: $f"
  git apply -p1 --whitespace=nowarn "$ROOT/patches/$f.patch"
started
  echo "  ok"
for f in 01-new-files 02-modify \
         03-manager-name-KSU4K 04a-manager-bootpatch-ui 04b-manager-bootpatch-code \
         04c-manager-read-device-boot 04d-manager-direct-install ; do
  echo "apply: $f"
  git apply -p1 --whitespace=nowarn "$ROOT/patches/$f.patch"
done

cat > /tmp/_x <<'X'
X
echo "源码树就绪：$OUT"
echo "内核编译：cd $OUT && make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- O=out <defconfig>"
echo "管理器：cd $OUT/manager && ./gradlew assembleDebug"
