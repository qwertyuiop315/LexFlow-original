package com.lexflow.pocket.inspect.model

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin

/**
 * 把声音换成听写模型要的样子：每 10 毫秒一格，每格 [BANDS] 个数，是由低到高各个音高的响度。
 *
 * 模型是照着 Kaldi 的算法训练的，每一步的取法和参数都要和它一致，差一点就会听错字。
 */
internal object Spectrum {
    const val BANDS = 80

    /** 相邻两格隔多少个采样点。 */
    const val STEP = Recording.RATE / 100

    /** 每格听 25 毫秒，补零到 [SIZE] 个点再算频率。 */
    private const val LENGTH = Recording.RATE / 40
    private const val SIZE = 512
    private const val LOWEST = 20.0
    private const val HIGHEST = Recording.RATE / 2 - 400.0
    private const val PREEMPHASIS = 0.97f

    /** 响度取对数，完全没声音时用它垫底，数值是单精度浮点的最小间隔。 */
    private const val FLOOR = 1.1920929e-7f

    private val WINDOW = FloatArray(LENGTH) { (0.5 - 0.5 * cos(2 * PI * it / (LENGTH - 1))).pow(0.85).toFloat() }
    private val BINS = Array(BANDS, ::band)

    fun of(samples: FloatArray): Array<FloatArray> = Array((samples.size + STEP / 2) / STEP) { loudness(cut(samples, it * STEP + STEP / 2 - LENGTH / 2)) }

    /** 从 [from] 起取一格。头尾不够的，照镜子那样倒着补。 */
    private fun cut(samples: FloatArray, from: Int) =
        FloatArray(LENGTH) {
            var at = from + it
            while (at !in samples.indices) at = if (at < 0) -at - 1 else 2 * samples.size - 1 - at
            samples[at]
        }

    private fun loudness(piece: FloatArray): FloatArray {
        val mean = piece.average().toFloat()
        val real = DoubleArray(SIZE)
        for (i in piece.indices) {
            val previous = piece[max(0, i - 1)] - mean
            real[i] = ((piece[i] - mean - PREEMPHASIS * previous) * WINDOW[i]).toDouble()
        }
        val power = power(real)
        return FloatArray(BANDS) { band ->
            val (first, weights) = BINS[band]
            var sum = 0.0
            for (i in weights.indices) sum += weights[i] * power[first + i]
            ln(max(sum.toFloat(), FLOOR))
        }
    }

    /** 一个音高段管哪几个频率、各占多少。相邻的段互相搭着，中间占得多、两头占得少。 */
    private fun band(index: Int): Pair<Int, DoubleArray> {
        val width = (mel(HIGHEST) - mel(LOWEST)) / (BANDS + 1)
        val left = mel(LOWEST) + index * width
        val weights = DoubleArray(SIZE / 2) { min(mel(it * Recording.RATE.toDouble() / SIZE) - left, left + 2 * width - mel(it * Recording.RATE.toDouble() / SIZE)) / width }
        val first = weights.indexOfFirst { it > 0 }
        return first to weights.sliceArray(first..weights.indexOfLast { it > 0 })
    }

    /** 人耳听起来差不多宽的音高，换成一样长的刻度。 */
    private fun mel(frequency: Double) = 1127 * ln(1 + frequency / 700)

    /** 快速傅里叶变换，返回每个频率的能量。 */
    private fun power(real: DoubleArray): DoubleArray {
        val imaginary = DoubleArray(SIZE)
        for (i in 0 until SIZE) {
            val mirrored = Integer.reverse(i) ushr (Integer.numberOfLeadingZeros(SIZE) + 1)
            if (i < mirrored) real[i] = real[mirrored].also { real[mirrored] = real[i] }
        }
        var half = 1
        while (half < SIZE) {
            for (turn in 0 until half) {
                val cosine = cos(PI * turn / half)
                val sine = -sin(PI * turn / half)
                for (a in turn until SIZE step 2 * half) {
                    val b = a + half
                    val x = real[b] * cosine - imaginary[b] * sine
                    val y = real[b] * sine + imaginary[b] * cosine
                    real[b] = real[a] - x
                    imaginary[b] = imaginary[a] - y
                    real[a] += x
                    imaginary[a] += y
                }
            }
            half *= 2
        }
        return DoubleArray(SIZE / 2) { real[it] * real[it] + imaginary[it] * imaginary[it] }
    }
}
