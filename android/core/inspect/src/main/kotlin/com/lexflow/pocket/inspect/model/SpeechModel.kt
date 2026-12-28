package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.ocr.Tensor
import com.lexflow.pocket.ocr.TensorModel

/**
 * 把一段普通话写成字，不带标点。模型是 k2-fsa 公开的流式 zipformer。
 *
 * 它分三份：[encoder] 每次听一小段，并记着前面听到的；[decoder] 看刚写下的两个字，猜后面会是什么；
 * [joiner] 把两边合起来定下一个字，字表存在它的元数据里。
 */
class SpeechModel(private val encoder: TensorModel, private val decoder: TensorModel, private val joiner: TensorModel) : AutoCloseable {
    private val words = requireNotNull(joiner.metadata("character")) { "听写模型里没有字表" }.split("\n")

    /** 还什么都没听到时的记忆，全是零。 */
    private val fresh =
        (encoder.inputs - SOUND).mapValues { (_, declared) ->
            val shape = LongArray(declared.size) { maxOf(declared[it], 1) }
            Tensor(shape, FloatArray(shape.reduce(Long::times).toInt()))
        }

    fun write(samples: FloatArray): String {
        // 前后都留一点安静：模型要听到后面才肯定得下前面的字，一开口就是话也容易漏掉头一个字。
        val sound = Spectrum.of(FloatArray(LEAD + samples.size + TAIL).also { samples.copyInto(it, LEAD) })
        val text = StringBuilder()
        var memory = fresh
        var recent = listOf(NOTHING, BLANK)
        var guess = guess(recent)
        for (from in 0..sound.size - WINDOW step ADVANCE) {
            val heard = encoder.run(memory + (SOUND to window(sound, from)))
            memory = memory.keys.zip(heard.drop(1)).toMap()
            for (frame in frames(heard.first())) {
                val word = joiner.run(mapOf("encoder_out" to frame, "decoder_out" to guess)).single().data.largest()
                if (word == BLANK || word == UNKNOWN) continue
                text.append(words[word])
                recent = listOf(recent.last(), word)
                guess = guess(recent)
            }
        }
        return text.toString()
    }

    override fun close() = listOf(encoder, decoder, joiner).forEach(TensorModel::close)

    private fun guess(recent: List<Int>): Tensor {
        val written = FloatArray(recent.size) { recent[it].toFloat() }
        return decoder.run(mapOf("y" to Tensor(longArrayOf(1, recent.size.toLong()), written))).single()
    }

    private fun window(sound: Array<FloatArray>, from: Int): Tensor {
        val data = FloatArray(WINDOW * Spectrum.BANDS)
        repeat(WINDOW) { sound[from + it].copyInto(data, it * Spectrum.BANDS) }
        return Tensor(longArrayOf(1, WINDOW.toLong(), Spectrum.BANDS.toLong()), data)
    }

    /** 听到的内容按时间切开，每份 40 毫秒，最多出一个字。 */
    private fun frames(heard: Tensor): List<Tensor> {
        val width = heard.shape.last().toInt()
        return List(heard.data.size / width) { Tensor(longArrayOf(1, width.toLong()), heard.data.copyOfRange(it * width, (it + 1) * width)) }
    }

    private fun FloatArray.largest(): Int = indices.maxBy(::get)

    private companion object {
        const val SOUND = "x"

        /** 每次看 39 格，往前走 32 格，导出模型时就定死了。 */
        const val WINDOW = 39
        const val ADVANCE = 32
        const val LEAD = Recording.RATE / 2
        const val TAIL = Recording.RATE / 2

        /** 字表里开头的几个不是字；-1 表示前面什么都没有。 */
        const val NOTHING = -1
        const val BLANK = 0
        const val UNKNOWN = 2
    }
}
