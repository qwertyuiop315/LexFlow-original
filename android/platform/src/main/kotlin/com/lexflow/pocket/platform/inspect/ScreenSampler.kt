package com.lexflow.pocket.platform.inspect

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.Image
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.DisplayMetrics
import android.view.WindowManager
import androidx.annotation.RequiresApi
import androidx.core.content.ContextCompat
import androidx.core.graphics.createBitmap
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.inspect.model.Recording
import com.lexflow.pocket.inspect.model.VoiceModel
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.platform.reading.Frame
import com.lexflow.pocket.platform.reading.Images
import com.lexflow.pocket.platform.reading.Images.toRgbImage
import com.lexflow.pocket.platform.reading.UnreadableImage
import kotlin.math.abs
import kotlin.math.min
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

/** 从屏幕上取几帧画面和同时放出来的声音。取够就停，全部留在手机里。 */
class ScreenSampler(private val context: Context) {
    /** 用户中途停掉、一帧都没取到时返回空。画面全黑时抛出能直接给用户看的说明。 */
    suspend fun sample(projection: MediaProjection): Specimen? =
        withContext(Dispatchers.Default) {
            // 安卓 14 起必须先登记回调，才能开始取画面。
            projection.registerCallback(object : MediaProjection.Callback() {}, Handler(Looper.getMainLooper()))
            try {
                coroutineScope {
                    val frames = async { frames(projection) }
                    val sound = async { if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) sound(projection) else null }
                    specimen(frames.await(), sound.await())
                }
            } finally {
                projection.stop()
            }
        }

    private fun specimen(frames: List<Frame>, sound: Recording?): Specimen? {
        if (frames.isEmpty()) return null
        if (frames.all { dark(it.image) }) throw UnreadableImage("取到的画面是黑的。这个应用可能不许看它的屏幕，可以把视频存下来或者点分享，再发给我看")
        val picture = Images.png(frames[frames.size / 2].image)
        // 几帧都一样，又没有声音，那就是一张静止的图。
        val moving = differs(frames.first().image, frames.last().image) || sound != null
        return Specimen(
            media = if (moving) Media.VIDEO else Media.IMAGE,
            arrival = Arrival.SCREEN,
            name = "屏幕上的内容",
            bytes = picture.size.toLong(),
            sample = Sample(if (moving) frames else frames.takeLast(1), sound, picture),
        )
    }

    private suspend fun frames(projection: MediaProjection): List<Frame> {
        val screen = screen()
        val scale = min(1.0, SHORT_SIDE / min(screen.widthPixels, screen.heightPixels))
        val width = (screen.widthPixels * scale).toInt()
        val height = (screen.heightPixels * scale).toInt()
        val reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2)
        val display = projection.createVirtualDisplay("lexflow", width, height, screen.densityDpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, reader.surface, null, null)
        try {
            // 等系统的确认窗口收起来，露出原来的画面。
            delay(SETTLE)
            val frames = mutableListOf<Frame>()
            repeat(FRAMES) { index ->
                // 画面不动时系统不再给新的一帧，沿用上一帧。
                val image = reader.acquireLatestImage()?.use { it.toRgbImage(width, height) } ?: frames.lastOrNull()?.image
                image?.let { frames += Frame(it, index * EVERY / 1000.0) }
                if (index < FRAMES - 1) delay(EVERY)
            }
            return frames
        } finally {
            display?.release()
            reader.close()
        }
    }

    /** 只听视频、直播这类放出来的声音，通话声系统不给。没有权限或者没有声音时返回空。 */
    @RequiresApi(Build.VERSION_CODES.Q)
    @SuppressLint("MissingPermission")
    private suspend fun sound(projection: MediaProjection): Recording? =
        withContext(Dispatchers.IO) {
            if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) return@withContext null
            val format = AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(VoiceModel.RATE).setChannelMask(AudioFormat.CHANNEL_IN_MONO).build()
            val playing =
                AudioPlaybackCaptureConfiguration.Builder(projection)
                    .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                    .addMatchingUsage(AudioAttributes.USAGE_GAME)
                    .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN)
                    .build()
            val recorder = AudioRecord.Builder().setAudioFormat(format).setBufferSizeInBytes(VoiceModel.RATE * 2).setAudioPlaybackCaptureConfig(playing).build()
            val samples = ShortArray((VoiceModel.RATE * (SETTLE + EVERY * (FRAMES - 1)) / 1000).toInt())
            var filled = 0
            try {
                recorder.startRecording()
                while (isActive && filled < samples.size) {
                    val count = recorder.read(samples, filled, min(CHUNK, samples.size - filled))
                    if (count <= 0) break
                    filled += count
                }
            } finally {
                recorder.release()
            }
            // 全是零说明没在放声音，或者那个应用不许录。
            if (samples.take(filled).none { abs(it.toInt()) > SILENT }) null else Recording(FloatArray(filled) { samples[it] / FULL })
        }

    private fun Image.toRgbImage(width: Int, height: Int): RgbImage {
        val plane = planes[0]
        // 每行末尾可能有补齐用的空位，先按带空位的宽度装进去再裁掉。
        val padded = plane.rowStride / plane.pixelStride
        val bitmap = createBitmap(padded, height)
        bitmap.copyPixelsFromBuffer(plane.buffer)
        return (if (padded == width) bitmap else Bitmap.createBitmap(bitmap, 0, 0, width, height)).toRgbImage()
    }

    @Suppress("DEPRECATION")
    private fun screen(): DisplayMetrics = DisplayMetrics().also { (context.getSystemService(Context.WINDOW_SERVICE) as WindowManager).defaultDisplay.getRealMetrics(it) }

    companion object {
        private const val FRAMES = 6
        private const val EVERY = 900L
        private const val SETTLE = 900L
        private const val SHORT_SIDE = 1080.0
        private const val CHUNK = 1600
        private const val SILENT = 32
        private const val FULL = 32768f

        /** 只抽一部分点来看，够判断了。 */
        private const val STEP = 97

        /** 差不多全黑。不许截屏的应用，系统给的就是黑的，只有状态栏还在。 */
        internal fun dark(image: RgbImage): Boolean {
            val points = image.pixels.indices step STEP
            return points.count { at -> (0..16 step 8).all { image.pixels[at] shr it and 0xFF < 12 } } > points.count() * 0.95
        }

        /** 两帧差得够不够多。状态栏的时间跳一下不算。 */
        internal fun differs(first: RgbImage, last: RgbImage): Boolean {
            if (first.pixels.size != last.pixels.size) return true
            var changed = 0
            for (at in first.pixels.indices step STEP) {
                val before = first.pixels[at]
                val after = last.pixels[at]
                val gap = (0..16 step 8).sumOf { abs((before shr it and 0xFF) - (after shr it and 0xFF)) }
                if (gap > 60) changed++
            }
            return changed > first.pixels.size / STEP / 50
        }
    }
}
