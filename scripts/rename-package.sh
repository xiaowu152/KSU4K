#!/usr/bin/env bash
# 把 KernelSU 管理器的包名换成 KSU4K 自己的，避开原版 KSU。
# 用法: rename-package.sh <manager目录> [新包名] [旧包名]
# 默认新包名 org.xiaowu152.ksu4k，源码目录树按包名自动推导（不再写死 com/xxx）。
set -euo pipefail

DIR="${1:?需要 manager 目录}"
NEW_ID="${2:-org.xiaowu152.ksu4k}"
OLD_ID="${3:-me.weishu.kernelsu}"
OLD_PATH="${OLD_ID//./\/}"
NEW_PATH="${NEW_ID//./\/}"
TOP_OLD="${OLD_PATH%%/*}"

cd "$DIR"

echo "包名: $OLD_ID -> $NEW_ID"

# 1) 文本引用（含 aidl，漏了它就会 Unresolved reference IKsuInterface）
grep -rl "$OLD_ID" \
  --include='*.kt' --include='*.kts' --include='*.java' --include='*.xml' --include='*.aidl' . \
  | xargs -r sed -i "s/${OLD_ID//./\\.}/${NEW_ID}/g"

# 2) 源码、测试、AIDL 目录一起搬家
for base in app/src/main/java app/src/test/java app/src/androidTest/java app/src/main/aidl ; do
  if [ -d "$base/$OLD_PATH" ]; then
    mkdir -p "$base/$(dirname "$NEW_PATH")"
    mv "$base/$OLD_PATH" "$base/$NEW_PATH"
    # 清掉搬空后的旧目录链（me/weishu 这种空壳留着会让人以为还有旧包）
    find "$base/$TOP_OLD" -depth -type d -empty -delete 2>/dev/null || true
    echo "moved: $base/$OLD_PATH -> $base/$NEW_PATH"
  fi
done

echo "残留旧包名文件数：$(grep -rl "$OLD_ID" . 2>/dev/null | wc -l)"
grep -nE 'namespace|applicationId' app/build.gradle.kts || true
ls "app/src/main/java/$NEW_PATH" 2>/dev/null | head -8 || true
if find app/src/main/aidl -name '*.aidl' | grep -q . ; then
  echo "aidl 位置："
  find app/src/main/aidl -name '*.aidl' | head -5
fi
