package com.lexflow.pocket.platform.inspect

import android.content.ContentResolver
import android.net.Uri
import android.provider.OpenableColumns
import com.lexflow.pocket.inspect.model.Recording
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.platform.reading.Frame
import com.lexflow.pocket.platform.reading.UnreadableImage

/** 从屏幕上取的样：几帧画面，可能还有一段声音。[picture] 是其中一帧的图，用来存档和算指纹。 */
class Sample(val frames: List<Frame>, val sound: Recording?, val picture: ByteArray)

/**
 * 送检的一份内容。
 *
 * 分享来的、自己选的带着原文件 [file]，复制来的带着文字 [words]，屏幕取样的带着 [sample]，三样只有一样。
 */
class Specimen(
    val media: Media,
    val arrival: Arrival,
    val name: String,
    val file: Uri? = null,
    val bytes: Long = 0,
    val words: String? = null,
    val sample: Sample? = null,
) {
    companion object {
        /** 截图和录屏的文件名都带着这些字，各家手机的写法不同。 */
        private val SCREEN = Regex("screen_?shot|screen_?record|截图|截屏|录屏|屏幕录制", RegexOption.IGNORE_CASE)
        private val EXTENSIONS =
            mapOf(
                Media.IMAGE to setOf("jpg", "jpeg", "png", "webp", "heic", "heif", "avif", "gif", "bmp"),
                Media.VIDEO to setOf("mp4", "mov", "m4v", "3gp", "mkv", "webm"),
                Media.AUDIO to setOf("mp3", "m4a", "aac", "wav", "amr", "ogg", "opus", "flac"),
            )

        fun words(text: String): Specimen = Specimen(Media.TEXT, Arrival.TYPED, "一段文字", bytes = text.toByteArray().size.toLong(), words = text)

        fun file(resolver: ContentResolver, uri: Uri, arrival: Arrival): Specimen {
            val (name, bytes) = describe(resolver, uri)
            val media = mediaOf(runCatching { resolver.getType(uri) }.getOrNull(), name) ?: throw UnreadableImage("这种文件看不了。图片、视频、录音和文字都可以")
            return Specimen(media, if (SCREEN.containsMatchIn(name)) Arrival.SCREENSHOT else arrival, name, uri, bytes)
        }

        internal fun mediaOf(type: String?, name: String): Media? {
            val kind = type?.substringBefore('/')
            val extension = name.substringAfterLast('.', "").lowercase()
            return when (kind) {
                "image" -> Media.IMAGE
                "video" -> Media.VIDEO
                "audio" -> Media.AUDIO
                // 有些应用分享录音时只说是普通文件，这时看扩展名。
                else -> EXTENSIONS.entries.firstOrNull { extension in it.value }?.key
            }
        }

        private fun describe(resolver: ContentResolver, uri: Uri): Pair<String, Long> {
            val columns = arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)
            val listed =
                runCatching {
                    resolver.query(uri, columns, null, null, null)?.use { row -> if (row.moveToFirst()) row.getString(0).orEmpty() to row.getLong(1) else null }
                }.getOrNull()
            return listed ?: (uri.lastPathSegment.orEmpty() to 0L)
        }
    }
}
