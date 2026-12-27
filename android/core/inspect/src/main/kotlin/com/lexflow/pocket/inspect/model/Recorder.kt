package com.lexflow.pocket.inspect.model

import kotlin.math.PI
import kotlin.math.ceil
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/** 解码好的录音，16 kHz 单声道。[whole] 为假表示录音太长，只取了前面 [LONGEST_SECONDS] 秒。 */
class Recording(val samples: FloatArray, val whole: Boolean = true) {
    val seconds: Double get() = samples.size.toDouble() / RATE

    companion object {
        const val RATE = 16_000
        const val LONGEST_SECONDS = 300
    }
}

/**
 * 边解码边把声音换成 16 kHz 攒起来，原来的采样率是 [rate]。
 *
 * 8 kHz 以上的高音 16 kHz 装不下，不先滤掉就会折回来变成杂音。滤波用加窗 sinc，
 * 长度、截止点和窗的形状取 ffmpeg 的默认值，这样才和电脑端听到的一样。
 */
class Recorder(private val rate: Int) {
    // 每 [phases] 个输出对应 [stride] 个输入，输出落在两个输入之间的位置只有 [phases] 种。
    private val phases = Recording.RATE / common(rate, Recording.RATE)
    private val stride = rate / common(rate, Recording.RATE)
    private val cutoff = min(1.0, CUTOFF * Recording.RATE / rate)
    private val length = ceil(TAPS / cutoff).toInt()
    private val center = (length - 1) / 2
    private val filters = Array(phases) { filter(it.toDouble() / phases) }

    /** 最近听到的 [length] 个采样点，循环使用。 */
    private val recent = FloatArray(length)
    private var heard = 0L
    private var kept = FloatArray(Recording.RATE)
    private var size = 0

    /** 攒够了，后面的不用再解。 */
    val full: Boolean get() = size >= MOST

    fun add(sample: Float) {
        if (rate == Recording.RATE) return keep(sample)
        recent[(heard++ % length).toInt()] = sample
        // 一个输出要用到前后各一半的输入，后一半到齐了才能算。
        while (size.toLong() * stride / phases + length - center <= heard) {
            keep(blend(filters[(size.toLong() * stride % phases).toInt()]))
        }
    }

    /** [whole] 为假表示后面还有没听的。 */
    fun finish(whole: Boolean): Recording {
        val expected = (heard * phases + stride - 1) / stride
        while (size < expected && !full) add(0f)
        return Recording(kept.copyOf(min(size, MOST)), whole)
    }

    private fun keep(sample: Float) {
        if (size == kept.size) kept = kept.copyOf(2 * size)
        kept[size++] = sample
    }

    private fun blend(filter: FloatArray): Float {
        var at = (heard % length).toInt()
        var sum = 0f
        for (weight in filter) {
            sum += weight * recent[at]
            if (++at == length) at = 0
        }
        return sum
    }

    /** 输出比第 [center] 个输入晚 [shift] 个采样点时，各个输入的权重。 */
    private fun filter(shift: Double): FloatArray {
        val exact =
            DoubleArray(length) {
                val distance = it - center - shift
                val edge = 2 * distance / length
                val angle = PI * distance * cutoff
                (if (angle == 0.0) 1.0 else sin(angle) / angle) * bessel(KAISER * sqrt((1 - edge * edge).coerceAtLeast(0.0)))
            }
        val sum = exact.sum()
        return FloatArray(length) { (exact[it] / sum).toFloat() }
    }

    private companion object {
        const val MOST = Recording.LONGEST_SECONDS * Recording.RATE

        /** ffmpeg 重采样的默认参数。 */
        const val TAPS = 32
        const val CUTOFF = 0.97
        const val KAISER = 9.0

        tailrec fun common(a: Int, b: Int): Int = if (b == 0) a else common(b, a % b)

        /** 零阶修正贝塞尔函数，凯泽窗要用。逐项相加，加到不影响结果为止。 */
        fun bessel(x: Double): Double {
            var term = 1.0
            var sum = 1.0
            var k = 1
            while (term > sum * 1e-12) {
                term *= (x / (2 * k)) * (x / (2 * k))
                sum += term
                k++
            }
            return sum
        }
    }
}
