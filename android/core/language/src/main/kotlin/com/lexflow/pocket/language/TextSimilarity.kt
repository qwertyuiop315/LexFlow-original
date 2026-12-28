package com.lexflow.pocket.language

import java.text.Normalizer
import kotlin.math.min

/** 两段文字有多接近，0 到 1。可以按字面比，也可以按意思比。 */
fun interface Likeness {
    fun between(first: String, second: String): Float

    /** [passage] 能不能回答 [question]。提问和条文的说法差得远，有的模型要先告诉它这是在提问。 */
    fun answers(question: String, passage: String): Float = between(question, passage)
}

/** 按共同出现的双字组合比较。句向量模型没有就绪时用它顶上。 */
object SurfaceLikeness : Likeness {
    override fun between(first: String, second: String): Float {
        val a = TextSimilarity.pairs(first)
        val b = TextSimilarity.pairs(second)
        return if (a.isEmpty() || b.isEmpty()) 0f else a.intersect(b).size.toFloat() / minOf(a.size, b.size)
    }
}

/** 比较两段文字的写法有多像。多图拼接、去重和测评都用它。 */
object TextSimilarity {
    private val IGNORED = Regex("""[\s\p{Punct}，。！？、；：“”‘’（）《》【】…—·～￥]""")

    /** 统一全角半角，去掉空白和标点，只比实质内容。 */
    fun normalized(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFKC).replace(IGNORED, "").lowercase()

    /** 挨着的两个字作为一组，不用分词就能比用词。 */
    fun pairs(text: String): Set<String> = normalized(text).windowed(2).toSet()

    /** 从 [a] 变成 [b] 至少要增删改几个字。 */
    fun editDistance(a: String, b: String): Int {
        var previous = IntArray(b.length + 1) { it }
        var current = IntArray(b.length + 1)
        for (i in 1..a.length) {
            current[0] = i
            for (j in 1..b.length) {
                val change = previous[j - 1] + if (a[i - 1] == b[j - 1]) 0 else 1
                current[j] = min(change, min(previous[j], current[j - 1]) + 1)
            }
            previous = current.also { current = previous }
        }
        return previous[b.length]
    }

    /** 1 表示一样，0 表示完全不同。 */
    fun similarity(a: String, b: String): Float {
        val first = normalized(a)
        val second = normalized(b)
        val longest = maxOf(first.length, second.length)
        return if (longest == 0) 1f else 1f - editDistance(first, second).toFloat() / longest
    }
}
