package com.lexflow.zuoshu.capture

import com.lexflow.zuoshu.platform.reading.UnreadableImage
import java.io.InputStream
import java.util.zip.ZipInputStream

/** 聊天应用导出的压缩包：一份文字记录，加上里面的图片。 */
class ChatArchive(val text: String, val pictures: List<Pair<String, ByteArray>>) {
    companion object {
        private const val MOST_ENTRIES = 200
        private const val MOST_PICTURES = 12
        private const val LARGEST_TOTAL = 60L * 1024 * 1024
        private val PICTURE = Regex("""\.(?:jpe?g|png|webp)$""", RegexOption.IGNORE_CASE)

        /** 压缩包来自外部，限制文件数和解开后的总大小；文件名只用来判断类型，不当路径用。 */
        fun read(input: InputStream): ChatArchive {
            val texts = mutableListOf<String>()
            val pictures = mutableListOf<Pair<String, ByteArray>>()
            var left = LARGEST_TOTAL
            ZipInputStream(input).use { zip ->
                repeat(MOST_ENTRIES) {
                    val entry = zip.nextEntry ?: return@use
                    val name = entry.name.substringAfterLast('/')
                    val wanted = name.endsWith(".txt", ignoreCase = true) || PICTURE.containsMatchIn(name) && pictures.size < MOST_PICTURES
                    if (entry.isDirectory || !wanted) return@repeat
                    val content = zip.readUpTo(left)
                    left -= content.size
                    if (name.endsWith(".txt", ignoreCase = true)) texts += content.decodeToString() else pictures += name to content
                }
            }
            if (texts.isEmpty()) throw UnreadableImage("压缩包里没有找到聊天记录")
            return ChatArchive(texts.joinToString("\n"), pictures)
        }

        private fun InputStream.readUpTo(limit: Long): ByteArray {
            val out = java.io.ByteArrayOutputStream()
            val chunk = ByteArray(1 shl 16)
            while (true) {
                val count = read(chunk)
                if (count < 0) return out.toByteArray()
                if (out.size() + count > limit) throw UnreadableImage("压缩包解开后太大了")
                out.write(chunk, 0, count)
            }
        }
    }
}
