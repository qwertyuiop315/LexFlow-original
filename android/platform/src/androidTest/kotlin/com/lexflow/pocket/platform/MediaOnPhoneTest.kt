package com.lexflow.pocket.platform

import android.content.Context
import android.net.Uri
import androidx.test.platform.app.InstrumentationRegistry
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.image.blue
import com.lexflow.pocket.image.green
import com.lexflow.pocket.image.red
import com.lexflow.pocket.platform.reading.Frame
import com.lexflow.pocket.platform.reading.OnDeviceReader
import com.lexflow.pocket.platform.reading.Sounds
import com.lexflow.pocket.platform.reading.UnreadableMedia
import com.lexflow.pocket.platform.reading.Videos
import java.io.File
import kotlin.math.abs
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** 用手机上真的解码器和推理引擎跑一遍。样本由 build_samples.sh 合成。 */
class MediaOnPhoneTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext

    private fun file(name: String, content: ByteArray): Uri = Uri.fromFile(File(context.cacheDir, name).apply { writeBytes(content) })

    private fun sample(name: String): ByteArray = InstrumentationRegistry.getInstrumentation().context.assets.open(name).use { it.readBytes() }

    private fun color(pixel: Int) = listOf(pixel.red, pixel.green, pixel.blue).map { if (it > 127) 1 else 0 }

    @Test
    fun evenlySpacedFramesStartAtTheBeginningAndStandUpright() {
        val video = file("turned.mp4", sample("turned.mp4"))
        assertEquals(6.0, checkNotNull(Videos.seconds(context, video)), 0.1)
        val frames = Videos.frames(context, video)
        assertEquals(listOf(0.0, 1.0, 2.0, 3.0, 4.0, 5.0), frames.map { checkNotNull(it.seconds) })
        // 旧系统在换颜色的那一刻会取到前一帧，所以看每一秒的正中。
        val halves = Videos.frames(context, video, 12).filterIndexed { i, _ -> i % 2 == 1 }
        val middles = halves.map { color(it.image.pixels[160 * it.image.width + 90]) }
        assertEquals("红绿蓝黄紫青，每秒一种", listOf(listOf(1, 0, 0), listOf(0, 1, 0), listOf(0, 0, 1), listOf(1, 1, 0), listOf(1, 0, 1), listOf(0, 1, 1)), middles)
        val first = frames.first().image
        assertEquals("转正以后是竖的", 180 to 320, first.width to first.height)
        assertEquals("白块转到左下角", listOf(1, 1, 1), color(first.pixels[310 * first.width + 10]))
    }

    @Test
    fun commonSoundFormatsBecomeTheSameTone() {
        listOf("tone.m4a", "tone.mp3", "tone.ogg", "tone.flac", "tone.wav").forEach { name ->
            val sound = checkNotNull(Sounds.decode(context, file(name, sample(name))))
            assertEquals(name, 2.0, sound.seconds, 0.06)
            val steady = sound.samples.drop(3_200).take(16_000)
            val waves = steady.zipWithNext().count { (before, after) -> before < 0 && after >= 0 }
            assertEquals("$name 的音高", 440.0, waves.toDouble(), 2.0)
            assertEquals("$name 的响度", 0.25f, steady.maxOf(::abs), 0.03f)
        }
    }

    @Test
    fun saysPlainlyWhatCannotBeRead() {
        assertNull("只有画面的视频没有声音", Sounds.decode(context, file("turned.mp4", sample("turned.mp4"))))
        val voice = file("wechat.amr", "\u0002#!SILK_V3".toByteArray() + ByteArray(2_000) { it.toByte() })
        assertTrue(checkNotNull(assertThrows(UnreadableMedia::class.java) { Sounds.decode(context, voice) }.message).contains("读不了"))
        val broken = file("broken.mp4", sample("turned.mp4").copyOf(1_000))
        assertThrows(UnreadableMedia::class.java) { Videos.frames(context, broken) }
        assertNull(Videos.seconds(context, broken))
        assertThrows(UnreadableMedia::class.java) { Videos.frames(context, Uri.fromFile(File(context.cacheDir, "missing.mp4"))) }
    }

    @Test
    fun modelsLoadAndScore() =
        runBlocking {
            val reader = OnDeviceReader(context.assets::open)
            val stripes = RgbImage(640, 480, IntArray(640 * 480) { (it % 640 * (it / 640) / 200 % 256) * 0x010101 })
            val seen = mutableListOf<Int>()
            assertEquals(1.5, reader.picture(listOf(Frame(stripes, 1.5)), seen::add).frames.single().seconds)
            assertEquals(listOf(1), seen)
            assertNull(reader.writing("太短了").verdict)
            reader.release()
        }
}
