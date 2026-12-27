package com.lexflow.zuoshu.platform.storage

import com.lexflow.zuoshu.matter.sha256
import java.io.File

/** 材料原件。按内容指纹命名，加密后存在应用私有目录，相册和其他应用都看不到。 */
class EvidenceFiles(private val directory: File, private val exposed: File, private val box: SecretBox) {
    /** 存入一份原件，返回它的指纹。同样的文件只存一份。 */
    fun save(content: ByteArray): String {
        val digest = sha256(content)
        val file = fileOf(digest)
        if (!file.exists()) {
            directory.mkdirs()
            file.writeBytes(box.seal(content, digest))
        }
        return digest
    }

    fun read(digest: String): ByteArray = box.open(fileOf(digest).readBytes(), digest)

    /** 内容和指纹对得上，说明从存进来到现在没有被改过。 */
    fun intact(digest: String): Boolean = runCatching { sha256(read(digest)) == digest }.getOrDefault(false)

    fun delete(digest: String) {
        fileOf(digest).delete()
    }

    /** 用户确认要分享后，解出一份临时文件给别的应用读。下次启动时清掉。 */
    fun expose(name: String, content: ByteArray): File {
        exposed.mkdirs()
        return exposed.resolve(name.replace(UNSAFE, "_")).apply { writeBytes(content) }
    }

    fun clearExposed() {
        exposed.deleteRecursively()
    }

    fun clear() {
        directory.deleteRecursively()
        clearExposed()
    }

    private fun fileOf(digest: String): File {
        require(DIGEST.matches(digest)) { "指纹格式不对" }
        return directory.resolve("$digest.bin")
    }

    private companion object {
        val DIGEST = Regex("[0-9a-f]{64}")
        val UNSAFE = Regex("""[^\w\u4e00-\u9fff.-]""")
    }
}
