package com.lexflow.pocket.platform.reading

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import android.provider.OpenableColumns
import androidx.core.graphics.scale
import androidx.exifinterface.media.ExifInterface
import com.lexflow.pocket.chat.CaptureTime
import com.lexflow.pocket.image.RgbImage
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.time.LocalDateTime
import kotlin.math.sqrt

/** 读进来的一张图。[original] 是没动过的原文件，用来留底；[image] 是识别用的像素。 */
class LoadedImage(val name: String, val original: ByteArray, val image: RgbImage, val capturedAt: LocalDateTime?)

/** 图片打不开时的说明，直接给用户看。 */
class UnreadableImage(message: String) : IOException(message)

object Images {
    private const val LARGEST_FILE = 40L * 1024 * 1024

    /** 识别时最多处理这么多像素，超长截图按比例缩小，免得内存不够。 */
    private const val MOST_PIXELS = 14_000_000L
    private const val WIDEST = 1440
    private const val THUMBNAIL = 360.0

    /** 分享进来的内容不可信：先看大小和格式，再解码。 */
    fun load(resolver: ContentResolver, uri: Uri): LoadedImage {
        val name = displayName(resolver, uri)
        val original =
            resolver.openInputStream(uri)?.use { input ->
                val buffer = ByteArrayOutputStream()
                val chunk = ByteArray(1 shl 16)
                while (true) {
                    val count = input.read(chunk)
                    if (count < 0) break
                    buffer.write(chunk, 0, count)
                    if (buffer.size() > LARGEST_FILE) throw UnreadableImage("图片超过 40 MB，太大了")
                }
                buffer.toByteArray()
            } ?: throw UnreadableImage("读不到这张图片，可能已经被删除")
        val exif = runCatching { ExifInterface(original.inputStream()) }.getOrNull()
        val takenAt = CaptureTime.fromName(name) ?: exif?.getAttribute(ExifInterface.TAG_DATETIME_ORIGINAL)?.let { CaptureTime.fromName(it.replace(":", "-")) }
        return LoadedImage(name, original, decode(original, exif?.rotationDegrees ?: 0), takenAt)
    }

    fun decode(content: ByteArray, rotation: Int = 0): RgbImage {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(content, 0, content.size, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) throw UnreadableImage("这个文件不是能识别的图片")
        val scale = scaleFor(bounds.outWidth, bounds.outHeight)
        val options = BitmapFactory.Options().apply { inSampleSize = Integer.highestOneBit((1 / scale).toInt().coerceAtLeast(1)) }
        val decoded = BitmapFactory.decodeByteArray(content, 0, content.size, options) ?: throw UnreadableImage("这张图片打不开，可能已经损坏")
        val width = (bounds.outWidth * scale).toInt()
        val sized = if (decoded.width > width) decoded.scale(width, (bounds.outHeight * scale).toInt()) else decoded
        val upright = if (rotation == 0) sized else Bitmap.createBitmap(sized, 0, 0, sized.width, sized.height, Matrix().apply { postRotate(rotation.toFloat()) }, true)
        return upright.toRgbImage()
    }

    private fun scaleFor(width: Int, height: Int): Double =
        minOf(1.0, WIDEST.toDouble() / minOf(width, height), sqrt(MOST_PIXELS.toDouble() / (width.toLong() * height)))

    fun png(image: RgbImage): ByteArray =
        ByteArrayOutputStream().use { output ->
            Bitmap.createBitmap(image.pixels, image.width, image.height, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.PNG, 100, output)
            output.toByteArray()
        }

    /** 列表里显示的小图。 */
    fun thumbnail(image: RgbImage): ByteArray =
        ByteArrayOutputStream().use { output ->
            val scale = minOf(1.0, THUMBNAIL / minOf(image.width, image.height))
            Bitmap.createBitmap(image.pixels, image.width, image.height, Bitmap.Config.ARGB_8888)
                .scale((image.width * scale).toInt().coerceAtLeast(1), (image.height * scale).toInt().coerceAtLeast(1))
                .compress(Bitmap.CompressFormat.JPEG, 80, output)
            output.toByteArray()
        }

    fun Bitmap.toRgbImage(): RgbImage {
        val readable = if (config == Bitmap.Config.ARGB_8888) this else copy(Bitmap.Config.ARGB_8888, false)
        return RgbImage(width, height, IntArray(width * height).also { readable.getPixels(it, 0, width, 0, 0, width, height) })
    }

    private fun displayName(resolver: ContentResolver, uri: Uri): String =
        runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
        }.getOrNull() ?: uri.lastPathSegment.orEmpty()
}
