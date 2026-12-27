package com.lexflow.pocket.platform.reading

import android.content.Context
import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import androidx.core.graphics.scale
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.platform.reading.Images.toRgbImage
import kotlin.math.max

/** 画面上某一刻。图片没有时间，[seconds] 为空。 */
class Frame(val image: RgbImage, val seconds: Double? = null)

/** 从视频里取画面，用系统自带的解码器。竖着拍的视频，系统会按文件里写的方向转正。 */
object Videos {
    /** 和电脑端一样，取出来的画面长边不超过这么多。 */
    private const val LONGEST_SIDE = 1280

    /** 时长，读不出来为空。文件坏了时，旧系统说的是 0。 */
    fun seconds(context: Context, uri: Uri): Double? = runCatching { open(context, uri) { it.seconds() } }.getOrNull()

    /** 等间隔取 [count] 帧。第一帧取自开头：国家标准要求显式标识放在起始画面。 */
    fun frames(context: Context, uri: Uri, count: Int = 6): List<Frame> =
        open(context, uri) { video ->
            val length = video.seconds() ?: 0.0
            (0 until count).map { it * length / count }.distinct().mapNotNull { seconds ->
                video.frameAt((seconds * 1_000_000).toLong())?.let { Frame(shrink(it), seconds) }
            }
        }.ifEmpty { throw UnreadableMedia(UNREADABLE) }

    private fun MediaMetadataRetriever.seconds(): Double? = extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull()?.takeIf { it > 0 }?.let { it / 1000.0 }

    /** 安卓 11 起可以要原色的画面。以前的系统按时间取，只给 16 位色，模型的分数会跟着变。 */
    private fun MediaMetadataRetriever.frameAt(micros: Long): Bitmap? =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            getFrameAtTime(micros, MediaMetadataRetriever.OPTION_CLOSEST, MediaMetadataRetriever.BitmapParams())
        } else {
            getFrameAtTime(micros, MediaMetadataRetriever.OPTION_CLOSEST)
        }

    private fun shrink(frame: Bitmap): RgbImage {
        val scale = LONGEST_SIDE.toDouble() / max(frame.width, frame.height)
        val sized = if (scale < 1) frame.scale((frame.width * scale).toInt(), (frame.height * scale).toInt()) else frame
        return sized.toRgbImage()
    }

    private fun <T> open(context: Context, uri: Uri, read: (MediaMetadataRetriever) -> T): T =
        openFile(context.contentResolver, uri).use { file ->
            val video = MediaMetadataRetriever()
            try {
                video.setDataSource(file.fileDescriptor, file.startOffset, file.length)
                read(video)
            } catch (e: RuntimeException) {
                // 文件坏了或格式不支持时，系统抛的是没有细分的 RuntimeException。
                throw UnreadableMedia(UNREADABLE, e)
            } finally {
                video.release()
            }
        }

    private const val UNREADABLE = "这段视频的画面读不出来，可能已经损坏，或者手机不支持它的格式"
}
