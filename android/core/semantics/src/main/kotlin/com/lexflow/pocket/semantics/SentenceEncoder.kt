package com.lexflow.pocket.semantics

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import com.lexflow.pocket.language.Likeness
import java.nio.LongBuffer
import kotlin.math.sqrt

/** 把一句话变成一个长度为 1 的向量，意思相近的话，向量也相近。 */
interface SentenceEncoder : AutoCloseable {
    fun encode(text: String): FloatArray
}

/** 在本机运行的中文句向量模型（bge-small-zh-v1.5 量化版），不联网。 */
class OnnxSentenceEncoder(model: ByteArray, private val tokenizer: WordPieceTokenizer, threads: Int) : SentenceEncoder {
    private val environment = OrtEnvironment.getEnvironment()
    private val session =
        OrtSession.SessionOptions().use { options ->
            options.setIntraOpNumThreads(threads)
            options.setInterOpNumThreads(1)
            environment.createSession(model, options)
        }

    override fun encode(text: String): FloatArray {
        val ids = tokenizer.encode(text, MAX_PIECES)
        val inputs =
            mapOf("input_ids" to ids, "attention_mask" to LongArray(ids.size) { 1 }, "token_type_ids" to LongArray(ids.size))
                .mapValues { (_, values) -> OnnxTensor.createTensor(environment, LongBuffer.wrap(values), longArrayOf(1, values.size.toLong())) }
        try {
            session.run(inputs).use { result ->
                val output = result[0] as OnnxTensor
                // 这个模型用第一个位置（[CLS]）的输出代表整句话。
                val vector = FloatArray(output.info.shape.last().toInt()).also(output.floatBuffer::get)
                val length = sqrt(vector.fold(0f) { sum, value -> sum + value * value })
                return FloatArray(vector.size) { vector[it] / length }
            }
        } finally {
            inputs.values.forEach(OnnxTensor::close)
        }
    }

    override fun close() = session.close()

    private companion object {
        const val MAX_PIECES = 256
    }
}

/** 按意思比较两段文字。向量算过一次就记住，同一批候选反复比较时不重复推理。 */
class MeaningLikeness(private val encoder: SentenceEncoder) : Likeness {
    private val vectors =
        object : LinkedHashMap<String, FloatArray>(64, 0.75f, true) {
            override fun removeEldestEntry(eldest: Map.Entry<String, FloatArray>) = size > REMEMBERED
        }

    override fun between(first: String, second: String): Float {
        val a = vector(first)
        val b = vector(second)
        var sum = 0f
        for (i in a.indices) sum += a[i] * b[i]
        return sum.coerceIn(0f, 1f)
    }

    override fun answers(question: String, passage: String): Float = between(ASKING + question, passage)

    @Synchronized
    private fun vector(text: String): FloatArray = vectors.getOrPut(text) { encoder.encode(text) }

    private companion object {
        const val REMEMBERED = 1000

        /** 这个模型训练时，拿来找资料的提问前面都加了这句话。 */
        const val ASKING = "为这个句子生成表示以用于检索相关文章："
    }
}
