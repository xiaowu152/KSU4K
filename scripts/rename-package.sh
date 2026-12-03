#!/usr/bin/env bash
# 把 KernelSU 管理器的包名换成 KSU4K 自己的，避开原版 KSU。
# 用法: rename-package.sh <manager目录>
set -euo pipefail

DIR="${1:?需要 manager 目录}"
NEW_ID="${2:-com.xiaowu152.ksu4k}"
OLD_ID="${3:-me.weishu.kernelsu}"

cd "$DIR"

grep -rl "$OLD_ID" \
  --include='*.kt' --include='*.kts' --include='*.java' --include='*.xml' --include='*.aidl' . \
  | xargs -r sed -i "s/me\\.weishu\\.kernelsu/${NEW_ID}/g"

for base in app/src/main/java app/src/test/java app/src/androidTest/java app/src/main/aidl ; do
  if [ -d "$base/me/weishu/kernelsu" ]; then
    mkdir -p "$base/com/xiaowu152"
    mv "$base/me/weishu/kernelsu" "$base/com/xiaowu152/ksu4k"
    rm -rf "$base/me"
    echo "moved: $base"
  fi
done

echo "残留旧包名文件数：$(grep -rl "$OLD_ID" . 2>/dev/null | wc -l)"
grep -nE 'namespace|applicationId' app/build.gradle.kts || true
ls app/src/main/java/com/xiaowu152/ksu4k 2>/dev/null | head -8 || true
