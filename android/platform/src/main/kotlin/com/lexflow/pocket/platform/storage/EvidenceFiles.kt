package com.lexflow.pocket.platform.storage

import com.lexflow.pocket.matter.sha256
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.EOFException
import java.io.File
import java.io.InputStream
import java.io.OutputStream
import java.security.DigestOutputStream
import java.security.MessageDigest

/**
 * 材料原件。按内容指纹命名，加密后存在应用私有目录，相册和其他应用都看不到。
 *
 * 视频可能有几百 MB，所以切成小段逐段加密，不整个读进内存。每段都写明是哪个文件的第几段、
 * 是不是最后一段，少一段、换个次序都打不开。
 */
class EvidenceFiles(private val directory: File, private val exposed: File, private val box: SecretBox) {
    fun save(content: ByteArray): String = save(content.inputStream(), sha256(content))

    /** 存入一份原件，返回它的指纹 [digest]。同样的文件只存一份。写到一半中断的不会留下半个文件。 */
    fun save(content: InputStream, digest: String): String {
        val file = fileOf(digest)
        if (file.exists()) return digest
        directory.mkdirs()
        val unfinished = directory.resolve("$digest.part")
        try {
            DataOutputStream(unfinished.outputStream().buffered()).use { out ->
                var index = 0
                var piece = content.readUpTo(PIECE)
                do {
                    val next = content.readUpTo(PIECE)
                    val sealed = box.seal(piece, purpose(digest, index++, last = next.isEmpty()))
                    out.writeInt(sealed.size)
                    out.write(sealed)
                    piece = next
                } while (piece.isNotEmpty())
            }
            check(unfinished.renameTo(file)) { "材料没有存好" }
        } finally {
            unfinished.delete()
        }
        return digest
    }

    /** 解密后写到 [target]。 */
    fun copyTo(digest: String, target: OutputStream) =
        DataInputStream(fileOf(digest).inputStream().buffered()).use { input ->
            var index = 0
            var size = input.readInt()
            while (size > 0) {
                val sealed = ByteArray(size).also(input::readFully)
                size = try { input.readInt() } catch (_: EOFException) { 0 }
                target.write(box.open(sealed, purpose(digest, index++, last = size == 0)))
            }
        }

    /** 开头的 [length] 个字节，不用把整个文件解开。 */
    fun head(digest: String, length: Int): ByteArray =
        DataInputStream(fileOf(digest).inputStream().buffered()).use { input ->
            val first = ByteArray(input.readInt()).also(input::readFully)
            box.open(first, purpose(digest, 0, last = input.read() < 0)).copyOf(length)
        }

    fun read(digest: String): ByteArray = ByteArrayOutputStream().also { copyTo(digest, it) }.toByteArray()

    /** 原来有多大。存盘时每段前面多 4 个字节的长度，段里多 12 字节随机数和 16 字节校验。 */
    fun size(digest: String): Long {
        val stored = fileOf(digest).length()
        val piece = PIECE + OVERHEAD
        return stored - (stored + piece - 1) / piece * OVERHEAD
    }

    /** 内容和指纹对得上，说明从存进来到现在没有被改过。 */
    fun intact(digest: String): Boolean =
        runCatching {
            val hash = MessageDigest.getInstance("SHA-256")
            copyTo(digest, DigestOutputStream(Nowhere, hash))
            hash.digest().joinToString("") { "%02x".format(it) } == digest
        }.getOrDefault(false)

    fun delete(digest: String) {
        fileOf(digest).delete()
    }

    /** 解出一份临时文件，给播放器或用户选的应用读。下次启动时清掉。 */
    fun expose(name: String, write: (OutputStream) -> Unit): File {
        exposed.mkdirs()
        return exposed.resolve(name.replace(UNSAFE, "_")).apply { outputStream().use(write) }
    }

    fun clearExposed() {
        exposed.deleteRecursively()
    }

    fun clear() {
        directory.deleteRecursively()
        clearExposed()
    }

    private fun purpose(digest: String, index: Int, last: Boolean) = "$digest/$index${if (last) "/end" else ""}"

    private fun fileOf(digest: String): File {
        require(DIGEST.matches(digest)) { "指纹格式不对" }
        return directory.resolve("$digest.bin")
    }

    /** 尽量读满 [size] 个字节，读到头就返回剩下的。系统自带的同名方法安卓 13 才有。 */
    private fun InputStream.readUpTo(size: Int): ByteArray {
        val piece = ByteArray(size)
        var filled = 0
        while (filled < size) {
            val count = read(piece, filled, size - filled)
            if (count < 0) break
            filled += count
        }
        return if (filled == size) piece else piece.copyOf(filled)
    }

    /** 只算指纹时用，写进来的都丢掉。 */
    private object Nowhere : OutputStream() {
        override fun write(byte: Int) = Unit

        override fun write(bytes: ByteArray, from: Int, count: Int) = Unit
    }

    private companion object {
        const val PIECE = 1 shl 20
        const val OVERHEAD = 4 + 12 + 16
        val DIGEST = Regex("[0-9a-f]{64}")
        val UNSAFE = Regex("""[^\w\u4e00-\u9fff.-]""")
    }
}
