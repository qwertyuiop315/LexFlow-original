package com.lexflow.youju.language

import java.text.Normalizer
import kotlin.math.min

/** 比较两段文字有多像。多图拼接、去重和测评都用它。 */
object TextSimilarity {
    private val IGNORED = Regex("""[\s\p{Punct}，。！？、；：“”‘’（）《》【】…—·～￥]""")

    /** 统一全角半角，去掉空白和标点，只比实质内容。 */
    fun normalized(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFKC).replace(IGNORED, "").lowercase()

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
