package me.weishu.kernelsu.ui.screen.bootpatch

import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import me.weishu.kernelsu.ui.util.BootImagePatcher
import java.io.File
import java.io.FileOutputStream

/**
 * KSU4K 的 4.x 刷入入口。
 *
 * 4.x 内核不是 GKI，上游那套"往 boot 里塞 LKM"走不通，只能替换 kernel 段：
 *   选 boot.img / init_boot.img + 选编好的 Image -> 解包 -> 换内核 -> 重打包 -> 另存
 * 产出的镜像用 fastboot flash boot <文件> 刷入。
 */
@Composable
fun BootPatchScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var bootUri by remember { mutableStateOf<Uri?>(null) }
    var kernelUri by remember { mutableStateOf<Uri?>(null) }
    var bootName by remember { mutableStateOf("") }
    var kernelName by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var log by remember { mutableStateOf("请选择 boot.img 和 Image。") }
    var pendingOutput by remember { mutableStateOf<File?>(null) }
    var devBootFile by remember { mutableStateOf<File?>(null) }

    fun displayName(uri: Uri?): String {
        if (uri == null) return ""
        context.contentResolver.query(uri, null, null, null, null)?.use { c ->
            val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (idx >= 0 && c.moveToFirst()) return c.getString(idx) ?: uri.lastPathSegment ?: ""
        }
        return uri.lastPathSegment ?: ""
    }

    fun suRun(cmd: String): String = runCatching {
        val p = ProcessBuilder("su", "-c", cmd).redirectErrorStream(true).start()
        val out = p.inputStream.bufferedReader().readText()
        p.waitFor()
        out
    }.getOrDefault("")

    /** 直接从本机 boot 分区读出镜像，页大小/cmdline/地址全在 header 里，不需要外部模板文件。 */
    fun readBootFromDevice(): String {
        val cache = File(context.cacheDir, "bootpatch").apply { mkdirs() }
        val out = File(cache, "device-boot.img")
        val cands = listOf(
            "/dev/block/by-name/boot",
            "/dev/block/by-name/init_boot",
            "/dev/block/bootdevice/by-name/boot",
            "/dev/block/platform/soc/1d84000.ufshc/by-name/boot",
        )
        for (c in cands) {
            if (out.exists()) out.delete()
            suRun("dd if=$c of=${out.absolutePath} bs=4096 2>&1 | tail -1")
            if (out.exists() && out.length() > 4096) {
                val hdr = ByteArray(8)
                out.inputStream().use { it.read(hdr) }
                if (String(hdr, Charsets.US_ASCII) == "ANDROID!") return c
            }
        }
        if (out.exists()) out.delete()
        return ""
    }

    val pickBoot = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            bootUri = uri
            bootName = displayName(uri)
            log = "已选择 boot: $bootName"
        }
    }
    val pickKernel = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            kernelUri = uri
            kernelName = displayName(uri)
            log = "已选择内核: $kernelName"
        }
    }
    val saveOutput = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
        val src = pendingOutput
        if (uri != null && src != null) {
            scope.launch(Dispatchers.IO) {
                runCatching {
                    context.contentResolver.openOutputStream(uri)?.use { out ->
                        src.inputStream().use { it.copyTo(out) }
                    }
                }.onSuccess {
                    withContext(Dispatchers.Main) { log = "已保存到所选位置：${displayName(uri)}\n\n用 fastboot flash boot <该文件> 刷入。" }
                }.onFailure {
                    withContext(Dispatchers.Main) { log = "保存失败: ${it.message}" }
                }
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Patch boot（4.x）", style = MaterialTheme.typography.headlineSmall)
        Text(
            "4.x 没有 GKI，不能像上游那样塞 LKM。「直接安装」把本机 boot 分区里的 kernel 段换成本机 Image 再写回；「修补」只生成文件，自己 fastboot 刷。",
            style = MaterialTheme.typography.bodyMedium,
        )

        Text("① 修补：用自己的 boot.img", style = MaterialTheme.typography.titleMedium)
        Text("给还没 root 的机器：选备份出来的 boot.img → 选 Image → 生成新镜像，自己 fastboot 刷。", style = MaterialTheme.typography.bodySmall)

        OutlinedButton(
            onClick = { pickBoot.launch(arrayOf("application/octet-stream", "application/x-raw-disk-image", "*/*")) },
            enabled = !busy,
            modifier = Modifier.fillMaxWidth(),
        ) { Text(if (bootName.isEmpty()) "选择 boot.img / init_boot.img" else "boot: $bootName") }

        Text("② 直接安装：给已 root 的机器", style = MaterialTheme.typography.titleMedium)
        Text("自动读本机 boot 分区、换内核、写回，重启生效。", style = MaterialTheme.typography.bodySmall)

        Button(
            onClick = {
                val k = kernelUri
                if (k == null) {
                    log = "先选一个 Image。"
                    return@Button
                }
                busy = true
                log = "直接安装：读本机 boot 分区 → 替换内核 → 写回…"
                scope.launch {
                    val res = withContext(Dispatchers.IO) {
                        runCatching {
                            val dev = readBootFromDevice()
                            if (dev.isEmpty()) throw BootImagePatcher.PatchException("读不到 boot 分区，先确认 root 已授权")
                            val dir = File(context.cacheDir, "bootpatch").apply { mkdirs() }
                            val src = File(dir, "device-boot.img")
                            val kf = File(dir, "Image")
                            context.contentResolver.openInputStream(k)?.use { i ->
                                FileOutputStream(kf).use { i.copyTo(it) }
                            } ?: throw BootImagePatcher.PatchException("读不到 Image")
                            val target = File(dir, "boot.img.ksu4k")
                            val info = BootImagePatcher.patch(src, kf, target)
                            val part = suRun("blockdev --getsize64 $dev").trim().toLongOrNull() ?: 0L
                            if (part > 0 && target.length() > part) {
                                throw BootImagePatcher.PatchException(
                                    "补丁后 ${target.length()} 字节 > 分区 $part 字节，请改用下面的「修补」再 fastboot 刷"
                                )
                            }
                            val dd = suRun("dd if=${target.absolutePath} of=$dev bs=4096 conv=fsync 2>&1 | tail -2").trim()
                            "已写回 $dev（分区 $part 字节）\n$dd\n\n$info"
                        }
                    }
                    withContext(Dispatchers.Main) {
                        busy = false
                        res.onSuccess {
                            log = "$it\n\n重启生效。开不了机就进 fastboot，把备份的原 boot 刷回去。"
                        }.onFailure {
                            log = "直接安装失败: ${it.message}"
                        }
                    }
                }
            },
            enabled = !busy && kernelUri != null,
            modifier = Modifier.fillMaxWidth(),
        ) { Text("直接安装（写回 boot 分区，需 root）") }

        OutlinedButton(
            onClick = { pickKernel.launch(arrayOf("application/octet-stream", "*/*")) },
            enabled = !busy,
            modifier = Modifier.fillMaxWidth(),
        ) { Text(if (kernelName.isEmpty()) "选择 Image（KSU4K 编出的内核）" else "Image: $kernelName") }

        Button(
            onClick = {
                val b = bootUri
                val k = kernelUri
                if (b == null || k == null) {
                    log = "修补需要两样：你备份出来的 boot.img，和 KSU4K 编出的 Image。"
                    return@Button
                }
                busy = true
                log = "处理中…"
                scope.launch {
                    val out = withContext(Dispatchers.IO) {
                        runCatching {
                            val dir = File(context.cacheDir, "bootpatch").apply { mkdirs() }
                            val kernelFile = File(dir, "Image")
                            val bootImg: File = run {
                                val dst = File(dir, "boot.img")
                                context.contentResolver.openInputStream(b)?.use { input ->
                                    FileOutputStream(dst).use { input.copyTo(it) }
                                } ?: throw BootImagePatcher.PatchException("读不到 boot.img")
                                dst
                            }
                            context.contentResolver.openInputStream(k)?.use { input ->
                                FileOutputStream(kernelFile).use { input.copyTo(it) }
                            } ?: throw BootImagePatcher.PatchException("读不到 Image")
                            val safe = bootName.ifEmpty { "boot" }
                                .replace(Regex("[^A-Za-z0-9._-]"), "_")
                                .removeSuffix(".img")
                            val target = File(dir, safe + ".ksu4k.img")
                            val info = BootImagePatcher.patch(bootImg, kernelFile, target)
                            target to info
                        }
                    }
                    withContext(Dispatchers.Main) {
                        busy = false
                        out.onSuccess { (file, info) ->
                            pendingOutput = file
                            log = "打包完成\n\n$info\n\n点下面按钮保存，然后用 fastboot 刷。"
                        }.onFailure {
                            log = "失败: ${it.message}"
                        }
                    }
                }
            },
            enabled = !busy && bootUri != null && kernelUri != null,
            modifier = Modifier.fillMaxWidth(),
        ) { Text("修补：生成新 boot.img（供 fastboot 刷）") }

        if (busy) {
            CircularProgressIndicator(modifier = Modifier.padding(8.dp))
        }

        Button(
            onClick = { saveOutput.launch((pendingOutput?.name) ?: "boot.ksu4k.img") },
            enabled = pendingOutput != null,
            modifier = Modifier.fillMaxWidth(),
        ) { Text("保存新镜像") }

        Spacer(Modifier.height(8.dp))
        Card(modifier = Modifier.fillMaxWidth()) {
            Text(
                log,
                modifier = Modifier.padding(12.dp),
                style = MaterialTheme.typography.bodySmall,
            )
        }
        Text(
            "注意：刷之前备份原 boot.img；改过内核的镜像必须匹配同一机型、同一内核版本的 boot.img 模板，" +
                "跨版本替换会直接起不来。",
            style = MaterialTheme.typography.bodySmall,
        )
    }
}
