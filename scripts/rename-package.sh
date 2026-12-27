#!/usr/bin/env bash
# 只改 APK 的 applicationId（装到手机上的“包名”），不动 Java/Kotlin 源码包。
#
# 为什么不能连源码包一起搬：
#   libkernelsu.so 导出的 JNI 符号是 Java_me_weishu_kernelsu_Natives_getVersion 这种名字，
#   jni.cc 里还有 FindClass("me/weishu/kernelsu/Natives$Profile")，都写死了 me.weishu.kernelsu。
#   把 Natives 搬到 org.xiaowu152.ksu4k 下，System.loadLibrary 能过，但第一次 JNI 调用就
#   UnsatisfiedLinkError —— 表现就是装上一点开就闪退。
#   Android 允许 applicationId 和 Java 包名不同：这样既能避开原版包名（可与原版共存），
#   又不用碰 JNI。
#
# 用法: rename-package.sh <manager目录> [新 applicationId] [旧 applicationId]
# 回归记录：2026-12-25 的 v0.1.0 就是因为连源码包一起搬了，装上一点开就闪退。
set -euo pipefail

DIR="${1:?需要 manager 目录}"
NEW_ID="${2:-org.xiaowu152.ksu4k}"
OLD_ID="${3:-me.weishu.kernelsu}"

# JNI 和 FindClass 写死的源码包名，必须与 namespace、源码目录、jni.cc 一致，且永远不跟着 applicationId 改
JAVA_PKG="me.weishu.kernelsu"

cd "$DIR"

GRADLE=app/build.gradle.kts
test -f "$GRADLE" || { echo "找不到 $GRADLE"; exit 1; }

echo "applicationId: $OLD_ID -> $NEW_ID（源码包保持 $JAVA_PKG，JNI 符号不动）"

python3 - "$GRADLE" "$NEW_ID" <<'PY'
import re, sys
p, new_id = sys.argv[1], sys.argv[2]
s = open(p, encoding='utf-8').read()

# 只改 applicationId 的默认值；保留 isPrBuild 的 .pr 分支
pat = re.compile(r'(val defaultManagerPackageName\s*=\s*if \(isPrBuild\)\s*"[^"]+"\s*else\s*)"[^"]+"')
s2, n = pat.subn(lambda m: m.group(1) + '"' + new_id + '"', s)
if n != 1:
    sys.exit(f'没找到 defaultManagerPackageName 的 else 分支（匹配 {n} 次），拒绝瞎改')

m = re.search(r'namespace\s*=\s*"([^"]+)"', s2)
if not m:
    sys.exit('build.gradle.kts 里没有 namespace，异常')
if m.group(1) != 'me.weishu.kernelsu':
    sys.exit(f'namespace 是 {m.group(1)}，不是 me.weishu.kernelsu，JNI 符号会对不上')

open(p, 'w', encoding='utf-8').write(s2)
print('defaultManagerPackageName ->', new_id, '; namespace =', m.group(1))
PY

# 硬断言：源码包、源码目录、JNI 符号名三方必须仍对得上
grep -q "namespace = \"$JAVA_PKG\"" "$GRADLE" || { echo "::error::namespace 被改了，JNI 符号会对不上"; exit 1; }
test -f "app/src/main/java/${JAVA_PKG//./\/}/Natives.kt" || { echo "::error::Natives.kt 不在 ${JAVA_PKG//./\/} 下，JNI 符号会对不上"; exit 1; }
grep -q 'Java_me_weishu_kernelsu_Natives_getVersion' app/src/main/cpp/jni.cc || { echo "::error::jni.cc 里的 JNI 符号名不是 me_weishu_kernelsu_*"; exit 1; }
grep -q "$NEW_ID" "$GRADLE" || { echo "::error::applicationId 没改成 $NEW_ID"; exit 1; }
echo "applicationId 已设为 $NEW_ID；源码包 $JAVA_PKG / JNI 符号未动"