#!/usr/bin/env bash
# 在已应用 01~04e 的 KernelSU 树上，加"旧证书已被吊销"的运行期横幅。
# 用法: add-revoked-banner.sh <KernelSU 源码根>
set -euo pipefail

ROOT="${1:?需要 KernelSU 源码根}"
# 改包名会把目录搬走，所以这里不写死路径，直接找 MainActivity.kt
MA=$(find "$ROOT/manager/app/src/main/java" -name MainActivity.kt 2>/dev/null | head -1)
test -n "$MA" || { echo "找不到 MainActivity.kt"; exit 1; }
UI=$(dirname "$MA")

cat > "$UI/RevokedCertBanner.kt" <<'KOTLIN'
package me.weishu.kernelsu.ui

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.security.MessageDigest

/** 已吊销的旧证书指纹（旧 keystore 曾提交进仓库，已泄露，不可再信）。 */
const val REVOKED_CERT_SHA256 = "C6BE2CDEDEFE5856AF13E27CB5624B3434F0D7C05852F6FFBED6F58DB474D735"

/** 当前 APK 签名证书的 SHA-256（大写十六进制）。 */
fun currentSigningCertSha256(context: Context): String? = runCatching {
    val pm = context.packageManager
    val pkg = context.packageName
    val sigs = if (Build.VERSION.SDK_INT > 27) {
        pm.getPackageInfo(pkg, PackageManager.GET_SIGNING_CERTIFICATES).signingInfo?.apkContentsSigners
    } else {
        @Suppress("DEPRECATION")
        pm.getPackageInfo(pkg, PackageManager.GET_SIGNATURES).signatures
    }
    val der = sigs?.firstOrNull()?.toByteArray() ?: return null
    MessageDigest.getInstance("SHA-256").digest(der)
        .joinToString("") { "%02X".format(it) }
}.getOrNull()

/**
 * 用已吊销证书签的包，在界面顶部挂红色横幅。
 * 旧 keystore 已泄露，谁都能签出"看起来一样"的包。
 */
@Composable
fun RevokedCertBanner(modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val isRevoked = remember(context) {
        currentSigningCertSha256(context)?.equals(REVOKED_CERT_SHA256, ignoreCase = true) == true
    }
    if (!isRevoked) return

    Text(
        text = "⚠ 此证书已被吊销（C6BE2CDE…D735），此管理器可能是伪造的，请到 github.com/xiaowu152/KSU4K 重新下载",
        color = Color.White,
        fontSize = 11.sp,
        fontWeight = FontWeight.SemiBold,
        modifier = modifier
            .fillMaxWidth()
            .background(Color(0xFFB3261E))
            .padding(horizontal = 10.dp, vertical = 6.dp),
    )
}
KOTLIN

python3 - "$UI/MainActivity.kt" <<'PY'
import re, sys
p = sys.argv[1]
s = open(p).read()
if 'RevokedCertBanner' in s:
    print('MainActivity 已含横幅，跳过'); sys.exit(0)

needle = 'when (uiMode) {'
idx = s.find(needle)
if idx < 0:
    print('找不到 when (uiMode) 块，无法注入'); sys.exit(1)
line_start = s.rfind('\n', 0, idx) + 1
indent = s[line_start:idx]

# 找块尾：紧跟其后的 "SideEffect { contentReady = true }"
end_marker = '\n' + indent + 'SideEffect { contentReady = true }'
end = s.find(end_marker, idx)
if end < 0:
    print('找不到 SideEffect 锚点，无法注入'); sys.exit(1)

block = s[line_start:end]
# 把块内每行加 4 空格缩进（非空行）
indented = '\n'.join(('    ' + l if l.strip() else l) for l in block.split('\n'))

new_block = (
    indent + 'Box(Modifier.fillMaxSize()) {\n'
    + indented
    + '\n' + indent + '    RevokedCertBanner(Modifier.align(Alignment.TopCenter))\n'
    + indent + '}'
)
s = s[:line_start] + new_block + s[end:]

if 'import androidx.compose.foundation.layout.fillMaxSize' not in s:
    anchor = 'import androidx.compose.foundation.layout.fillMaxWidth'
    if anchor in s:
        s = s.replace(anchor, 'import androidx.compose.foundation.layout.fillMaxSize\n' + anchor, 1)
    else:
        a2 = 'import androidx.compose.foundation.layout.Box'
        s = s.replace(a2, a2 + '\nimport androidx.compose.foundation.layout.fillMaxSize', 1)
open(p, 'w').write(s)
print('MainActivity 注入完成')
PY

# 新文件的 package 必须跟 MainActivity 一致（可能已被 rename-package.sh 改过）
PKG=$(grep -m1 '^package ' "$UI/MainActivity.kt" | sed 's/^package[[:space:]]*//; s/;.*//; s/[[:space:]]*$//')
sed -i "1s|^package[[:space:]].*|package ${PKG}|" "$UI/RevokedCertBanner.kt"
echo "横幅注入完成：$UI/RevokedCertBanner.kt（package=${PKG}）"
