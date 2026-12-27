package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.ocr.Tensor
import com.lexflow.pocket.ocr.TensorModel
import kotlin.math.min

/** 找出录音里哪些时候有人在说话，用的是 Silero VAD。它每次听 32 毫秒，并记着前面听到的。 */
class SpeechFinder(private val model: TensorModel) : AutoCloseable by model {
    /** 每 [STEP] 个采样点给一个 0 到 1 的把握。 */
    fun listen(samples: FloatArray): FloatArray {
        var memory = Tensor(longArrayOf(2, 1, 128), FloatArray(256))
        // 每次都带上前一段末尾的几个采样点，接缝处才听得清。
        val heard = FloatArray(CONTEXT + STEP)
        return FloatArray((samples.size + STEP - 1) / STEP) { index ->
            val from = index * STEP
            val until = min(from + STEP, samples.size)
            heard.copyInto(heard, 0, STEP)
            samples.copyInto(heard, CONTEXT, from, until)
            heard.fill(0f, CONTEXT + until - from)
            val (speech, next) = model.run(mapOf("input" to Tensor(longArrayOf(1, heard.size.toLong()), heard), "state" to memory, "sr" to SAMPLE_RATE))
            memory = next
            speech.data.single()
        }
    }

    companion object {
        const val STEP = 512
        private const val CONTEXT = 64
        private val SAMPLE_RATE = Tensor(longArrayOf(), floatArrayOf(VoiceModel.RATE.toFloat()))
    }
}
