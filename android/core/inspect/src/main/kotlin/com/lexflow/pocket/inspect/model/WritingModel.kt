package com.lexflow.pocket.inspect.model

import java.util.zip.CRC32
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.sqrt
import kotlinx.serialization.Serializable

/**
 * 看中文写作风格的模型：数每个字、每两个挨着的字出现几次，加权求和。
 *
 * 算法和权重都和电脑端的 services/ai-origin/style_model.py 相同，权重文件里就是这两个字段。
 */
@Serializable
class WritingModel(private val bias: Double, private val coef: DoubleArray) {
    fun read(text: String): WritingReading {
        val hanzi = text.count { it in HANZI }
        return WritingReading(hanzi, if (hanzi < WritingReading.LEAST_HANZI) null else score(text))
    }

    private fun score(text: String): Double {
        val characters = text.replace(BLANKS, " ").trim(' ').codePoints().toArray().map { String(Character.toChars(it)) }
        val counts = HashMap<Int, Int>()
        characters.forEach { counts.merge(slot(it), 1, Int::plus) }
        characters.zipWithNext { first, second -> counts.merge(slot(first + SEPARATOR + second), 1, Int::plus) }
        val strengths = counts.mapValues { (_, count) -> 1 + ln(count.toDouble()) }
        // 文章有长有短，除以总长度才能放在一起比。
        val length = sqrt(strengths.values.sumOf { it * it })
        val sum = bias + strengths.entries.sumOf { (slot, strength) -> coef[slot] * strength / length }
        return 1 / (1 + exp(-sum))
    }

    /** 字和词组太多，不逐个存权重，按校验码归到固定的几千格里。 */
    private fun slot(piece: String): Int = (CRC32().apply { update(piece.toByteArray()) }.value % coef.size).toInt()

    private companion object {
        val HANZI = '\u4E00'..'\u9FFF'
        const val SEPARATOR = "\u0000"

        /** 各种空白都写出来：不同系统的正则对「空白」的理解不一样。 */
        val BLANKS = Regex("[\\t-\\r\\u001C-\\u0020\\u0085\\u00A0\\u1680\\u2000-\\u200A\\u2028\\u2029\\u202F\\u205F\\u3000]+")
    }
}
