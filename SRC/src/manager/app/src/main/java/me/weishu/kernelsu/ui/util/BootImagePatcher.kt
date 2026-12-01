package me.weishu.kernelsu.ui.util

import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest

/**
 * KSU4K: 4.x 内核没有 GKI，不能像上游那样往 boot 里塞 LKM。
 * 只能把编好的 Image 直接替换进 boot.img / init_boot.img 的 kernel 段，再重打包。
 *
 * 这里实现 AOSP boot image header v0 / v1 / v2 的解析与重打包，纯 Kotlin，无 native 依赖，
 * 对应 tools 里的 bootimg_kit.py（字段偏移、page 对齐、id 重算规则一致）。
 */
object BootImagePatcher {

    private const val MAGIC = "ANDROID!"
    private const val BOOT_MAGIC_SIZE = 8
    private const val BOOT_NAME_SIZE = 16
    private const val BOOT_ARGS_SIZE = 512
    private const val BOOT_ID_SIZE = 32
    private const val BOOT_EXTRA_ARGS_SIZE = 1024

    data class Header(
        val headerVersion: Int,
        val kernelSize: Int,
        val kernelAddr: Long,
        val ramdiskSize: Int,
        val ramdiskAddr: Long,
        val secondSize: Int,
        val secondAddr: Long,
        val tagsAddr: Long,
        val pageSize: Int,
        val osVersion: Int,
        val name: ByteArray,
        val cmdline: ByteArray,
        val id: ByteArray,
        val extraCmdline: ByteArray,
        val recoveryDtboSize: Int,
        val recoveryDtboOffset: Long,
        val headerSize: Int,
        val dtbSize: Int,
        val dtbAddr: Long,
    )

    class PatchException(message: String) : Exception(message)

    private fun align(value: Int, page: Int): Int =
        if (page <= 0) value else ((value + page - 1) / page) * page

    fun readHeader(file: File): Header {
        RandomAccessFile(file, "r").use { raf ->
            val buf = ByteArray(1660)
            val n = raf.read(buf)
            if (n < 1632) throw PatchException("文件太小，不是 boot image")
            val bb = ByteBuffer.wrap(buf).order(ByteOrder.LITTLE_ENDIAN)

            val magic = ByteArray(BOOT_MAGIC_SIZE)
            bb.get(magic)
            if (String(magic, Charsets.US_ASCII) != MAGIC) {
                throw PatchException("magic 不是 ANDROID!，这可能是 vendor_boot 或已压缩的镜像")
            }
            val kernelSize = bb.getInt(8)
            val kernelAddr = bb.getInt(12).toLong() and 0xffffffffL
            val ramdiskSize = bb.getInt(16)
            val ramdiskAddr = bb.getInt(20).toLong() and 0xffffffffL
            val secondSize = bb.getInt(24)
            val secondAddr = bb.getInt(28).toLong() and 0xffffffffL
            val tagsAddr = bb.getInt(32).toLong() and 0xffffffffL
            val pageSize = bb.getInt(36)
            val headerVersion = bb.getInt(40)
            val osVersion = bb.getInt(44)

            val name = ByteArray(BOOT_NAME_SIZE)
            bb.position(48); bb.get(name)
            val cmdline = ByteArray(BOOT_ARGS_SIZE)
            bb.position(64); bb.get(cmdline)
            val id = ByteArray(BOOT_ID_SIZE)
            bb.position(576); bb.get(id)
            val extraCmdline = ByteArray(BOOT_EXTRA_ARGS_SIZE)
            bb.position(608); bb.get(extraCmdline)

            if (headerVersion !in 0..2) throw PatchException("不支持的 header 版本 v$headerVersion")
            if (pageSize <= 0 || pageSize > 65536) throw PatchException("pageSize 异常: $pageSize")
            if (kernelSize <= 0) throw PatchException("kernel_size 为 0，镜像里没有内核段")

            var recoveryDtboSize = 0
            var recoveryDtboOffset = 0L
            var headerSize = 0
            var dtbSize = 0
            var dtbAddr = 0L
            if (headerVersion >= 1) {
                if (n < 1648) throw PatchException("header v$headerVersion 截断")
                recoveryDtboSize = bb.getInt(1632)
                recoveryDtboOffset = bb.getLong(1636)
                headerSize = bb.getInt(1644)
            }
            if (headerVersion >= 2) {
                if (n < 1660) throw PatchException("header v2 截断")
                dtbSize = bb.getInt(1648)
                dtbAddr = bb.getLong(1652)
            }

            return Header(
                headerVersion, kernelSize, kernelAddr, ramdiskSize, ramdiskAddr,
                secondSize, secondAddr, tagsAddr, pageSize, osVersion,
                name, cmdline, id, extraCmdline,
                recoveryDtboSize, recoveryDtboOffset, headerSize, dtbSize, dtbAddr,
            )
        }
    }

    private fun readSegment(raf: RandomAccessFile, start: Int, size: Int): ByteArray {
        if (size == 0) return ByteArray(0)
        raf.seek(start.toLong())
        val b = ByteArray(size)
        raf.readFully(b)
        return b
    }

    /**
     * 把 [kernel] 替换进 [boot] 的 kernel 段，写 [out]。
     * @return 生成信息（原/新 kernel 大小、重算后的 id）
     */
    fun patch(boot: File, kernel: File, out: File): String {
        val h = readHeader(boot)
        val newKernel = kernel.readBytes()
        if (newKernel.size < 1024) throw PatchException("内核文件太小，不像 Image")

        // arm64 Image 头是 0x00080000 之类的小端 magic；x86 bzImage 是 'MZ' + 0x53726448
        val head = ByteBuffer.wrap(newKernel.copyOfRange(0, minOf(64, newKernel.size)))
            .order(ByteOrder.LITTLE_ENDIAN)
        val mz = String(newKernel.copyOfRange(0, 2), Charsets.US_ASCII)
        val looksLikeX86 = mz == "MZ"
        val looksLikeArm64 = newKernel.size > 0x38 &&
            head.getInt(0x38).let { it == 0x644d5241 || it == 0x644d5241 } // "ARMd"
        if (!looksLikeX86 && !looksLikeArm64) {
            // 不强拦，压缩内核（Image.gz 等）也可能被用，只给提示
            android.util.Log.w("KSU4K", "内核头未识别为原始 Image/bzImage，继续按二进制替换")
        }

        RandomAccessFile(boot, "r").use { raf ->
            val page = h.pageSize
            val kernelStart = page
            val ramdiskStart = kernelStart + align(h.kernelSize, page)
            val secondStart = ramdiskStart + align(h.ramdiskSize, page)
            val dtboStart = secondStart + align(h.secondSize, page)
            val dtbStart = if (h.headerVersion >= 2) dtboStart + align(h.recoveryDtboSize, page) else dtboStart

            val ramdisk = readSegment(raf, ramdiskStart, h.ramdiskSize)
            val second = readSegment(raf, secondStart, h.secondSize)
            val dtbo = if (h.headerVersion >= 1) readSegment(raf, dtboStart, h.recoveryDtboSize) else ByteArray(0)
            val dtb = if (h.headerVersion >= 2) readSegment(raf, dtbStart, h.dtbSize) else ByteArray(0)

            // 重算 id = SHA1(kernel + ramdisk + second + [dtbo] + [dtb])
            val md = MessageDigest.getInstance("SHA-1")
            md.update(newKernel)
            md.update(ramdisk)
            md.update(second)
            if (h.headerVersion >= 1) md.update(dtbo)
            if (h.headerVersion >= 2) md.update(dtb)
            val newId = md.digest()
            val id = ByteArray(BOOT_ID_SIZE)
            System.arraycopy(newId, 0, id, 0, minOf(newId.size, BOOT_ID_SIZE))

            val bb = ByteBuffer.allocate(1660).order(ByteOrder.LITTLE_ENDIAN)
            bb.put(MAGIC.toByteArray(Charsets.US_ASCII))
            bb.position(8); bb.putInt(newKernel.size)
            bb.position(12); bb.putInt(h.kernelAddr.toInt())
            bb.position(16); bb.putInt(h.ramdiskSize)
            bb.position(20); bb.putInt(h.ramdiskAddr.toInt())
            bb.position(24); bb.putInt(h.secondSize)
            bb.position(28); bb.putInt(h.secondAddr.toInt())
            bb.position(32); bb.putInt(h.tagsAddr.toInt())
            bb.position(36); bb.putInt(page)
            bb.position(40); bb.putInt(h.headerVersion)
            bb.position(44); bb.putInt(h.osVersion)
            bb.position(48); bb.put(h.name)
            bb.position(64); bb.put(h.cmdline)
            bb.position(576); bb.put(id)
            bb.position(608); bb.put(h.extraCmdline)
            if (h.headerVersion >= 1) {
                bb.position(1632); bb.putInt(h.recoveryDtboSize)
                bb.position(1636); bb.putLong(h.recoveryDtboOffset)
                bb.position(1644); bb.putInt(h.headerSize)
            }
            if (h.headerVersion >= 2) {
                bb.position(1648); bb.putInt(h.dtbSize)
                bb.position(1652); bb.putLong(h.dtbAddr)
            }

            val total = kernelStart + align(newKernel.size, page) +
                align(h.ramdiskSize, page) + align(h.secondSize, page) +
                (if (h.headerVersion >= 1) align(h.recoveryDtboSize, page) else 0) +
                (if (h.headerVersion >= 2) align(h.dtbSize, page) else 0)

            out.parentFile?.mkdirs()
            RandomAccessFile(out, "rw").use { o ->
                o.setLength(0)
                o.setLength(total.toLong())
                o.seek(0); o.write(bb.array())
                o.seek(kernelStart.toLong()); o.write(newKernel)
                o.seek(ramdiskStart.toLong()); o.write(ramdisk)
                o.seek(secondStart.toLong()); o.write(second)
                if (h.headerVersion >= 1) {
                    o.seek(dtboStart.toLong()); o.write(dtbo)
                }
                if (h.headerVersion >= 2) {
                    o.seek(dtbStart.toLong()); o.write(dtb)
                }
            }

            return "header v${h.headerVersion}  page=${page}B\n" +
                "kernel: ${h.kernelSize} -> ${newKernel.size} bytes\n" +
                "id: ${hex(h.id)} -> ${hex(id)}\n" +
                "输出: ${out.name} (${total} bytes)"
        }
    }

    private fun hex(b: ByteArray): String =
        b.joinToString("") { "%02x".format(it) }
}
