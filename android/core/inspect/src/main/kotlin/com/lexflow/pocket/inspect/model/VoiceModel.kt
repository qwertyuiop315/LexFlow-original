package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.ocr.Tensor
import com.lexflow.pocket.ocr.TensorModel
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.min
import kotlin.math.sqrt

/** 解码好的录音，16 kHz 单声道。[whole] 为假表示录音太长，只取了前面 [VoiceModel.LONGEST_SECONDS] 秒。 */
class Recording(val samples: FloatArray, val whole: Boolean = true) {
    val seconds: Double get() = samples.size.toDouble() / VoiceModel.RATE
}

/**
 * 听声音的模型 AASIST，分辨说话声是不是合成或变声的。
 *
 * 每次听 4 秒，往后挪 2 秒再听。太轻的、爆音的、没什么人说话的片段不打分，免得它对着噪声乱猜。
 */
class VoiceModel(private val speech: SpeechFinder, private val judge: TensorModel) : AutoCloseable {
    /** 每听完一段调用一次 [onHeard]，它抛出异常就停下。不到 1 秒的录音不打分。 */
    fun read(recording: Recording, onHeard: (done: Int, total: Int) -> Unit = { _, _ -> }): VoiceReading {
        val samples = recording.samples
        if (samples.size < RATE) return VoiceReading(recording.seconds, emptyList())
        val talking = speech.listen(samples)
        val starts = starts(samples.size)
        val segments =
            starts.mapIndexed { index, start ->
                segment(samples, talking, start).also { onHeard(index + 1, starts.size) }
            }
        return VoiceReading(recording.seconds, segments, recording.whole)
    }

    /** 每段从哪里开始。最后一段往前靠，保证听到结尾。 */
    private fun starts(length: Int): List<Int> =
        if (length <= WINDOW) listOf(0) else ((0..length - WINDOW step WINDOW / 2) + (length - WINDOW)).distinct()

    private fun segment(samples: FloatArray, talking: FloatArray, start: Int): VoiceSegment {
        val end = min(start + WINDOW, samples.size)
        val skipped = unfit(samples, talking, start, end)
        val score = if (skipped == null) score(samples, start, end) else null
        return VoiceSegment(start.toDouble() / RATE, end.toDouble() / RATE, score, skipped)
    }

    private fun unfit(samples: FloatArray, talking: FloatArray, start: Int, end: Int): String? {
        val length = end - start
        val loudness = sqrt((start until end).sumOf { samples[it].toDouble() * samples[it] } / length)
        val clipped = (start until end).count { abs(samples[it]) >= FULL }
        val steps = start / SpeechFinder.STEP until (end + SpeechFinder.STEP - 1) / SpeechFinder.STEP
        val spoken = steps.count { talking[it] >= SPOKEN }
        return when {
            loudness < QUIETEST -> "声音太轻"
            clipped > MOST_CLIPPED * length -> "爆音太多"
            spoken < LEAST_SPOKEN * steps.count() -> "说话声太少"
            else -> null
        }
    }

    /** 不够一段长的，从头重复到够长，和训练时一样。模型输出两个数，前一个是合成，后一个是真人。 */
    private fun score(samples: FloatArray, start: Int, end: Int): Double {
        val heard = FloatArray(WINDOW) { samples[start + it % (end - start)] }
        val (fake, human) = judge.run(mapOf("waveform" to Tensor(longArrayOf(1, WINDOW.toLong()), heard))).single().data
        return 1 / (1 + exp((human - fake).toDouble()))
    }

    override fun close() {
        speech.close()
        judge.close()
    }

    companion object {
        const val RATE = 16_000
        const val LONGEST_SECONDS = 300
        private const val WINDOW = 64_600

        /** 一段能不能打分的门槛，和电脑端相同。 */
        private const val QUIETEST = 0.001
        private const val FULL = 0.999f
        private const val MOST_CLIPPED = 0.05
        private const val SPOKEN = 0.5f
        private const val LEAST_SPOKEN = 0.2
    }
}
