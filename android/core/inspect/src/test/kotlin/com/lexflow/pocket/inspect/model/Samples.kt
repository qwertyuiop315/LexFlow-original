package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.image.RgbImage
import java.nio.ByteBuffer
import java.nio.ByteOrder
import javax.sound.sampled.AudioSystem
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.roundToInt
import kotlin.math.sin

/** 测试用的画面和声音，除了一句真人录音，都由程序生成。公式和 evaluation/inspect/reference.py 相同，要改两边一起改。 */
internal object Samples {
    private val VOWELS = listOf(intArrayOf(730, 1090, 2440), intArrayOf(270, 2290, 3010), intArrayOf(300, 870, 2240))

    /** 三种颜色各是一组疏密渐变的条纹。 */
    fun pattern(width: Int, height: Int, scale: Int): RgbImage {
        val pixels =
            IntArray(width * height) { at ->
                val x = at % width
                val y = at / width
                val red = x * y / (40 * scale) % 256
                val green = (x * x / (90 * scale) + y) % 256
                val blue = (y * y / (70 * scale) + x) % 256
                (red shl 16) or (green shl 8) or blue
            }
        return RgbImage(width, height, pixels)
    }

    /** 读 16 kHz 单声道的 WAV。 */
    fun speech(wav: ByteArray): FloatArray =
        AudioSystem.getAudioInputStream(wav.inputStream()).use { sound ->
            val samples = ByteBuffer.wrap(sound.readBytes()).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
            FloatArray(samples.remaining()) { samples[it] / 32_768f }
        }

    /** 声带脉冲加一点气声，过三个共振峰，每 0.1 秒换一个元音；说到 [spoken] 秒为止。 */
    fun voice(seconds: Double, spoken: Double): FloatArray {
        val memory = Array(3) { DoubleArray(2) }
        var phase = 0.0
        var low = 0.0
        var seed = 1L
        return FloatArray((seconds * 16_000).toInt()) { i ->
            phase += 120.0 / 16_000
            val pulse = if (phase >= 1) 1.0 else 0.0
            phase -= pulse
            seed = (seed * 1_103_515_245 + 12_345) % (1L shl 31)
            low = 0.9 * low + 0.1 * (pulse + 0.02 * (seed / (1L shl 30).toDouble() - 1))
            var sound = if (i < spoken * 16_000) low * sin(PI * (i % 1600) / 1600) else 0.0
            VOWELS[i / 1600 % 3].forEachIndexed { k, formant ->
                val r = exp(-PI * (60 + 30 * k) / 16_000)
                val turn = 2 * r * cos(2 * PI * formant / 16_000)
                sound += turn * memory[k][0] - r * r * memory[k][1]
                memory[k][1] = memory[k][0]
                memory[k][0] = sound
                sound *= 1 - r
            }
            (sound * 900 * 32_768).roundToInt() / 32_768f
        }
    }
}
