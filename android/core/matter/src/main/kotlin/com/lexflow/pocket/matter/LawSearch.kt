package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.Article
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.TextSimilarity
import kotlin.math.ln

data class LawHit(val article: Article, val score: Float)

/** 用大白话找法条。只在法规库里找，找不到就说找不到，不编造条文。 */
class LawSearch(
    pack: KnowledgePack,
    private val likeness: Likeness,
    private val shares: Shares = Shares(),
    /** 低于这个分数就当作没找到。 */
    private val minimum: Float = MINIMUM,
) {
    private val articles = pack.lawList.flatMap(pack::articlesOf)
    private val wording = Wording(articles.map { (it.asked + it.plain + it.text).joinToString("\n") })

    fun search(question: String, limit: Int = 5): List<LawHit> {
        val shared = wording.shared(question)
        return articles
            .mapIndexed { index, article -> LawHit(article, meaning(question, article) + shared[index] * shares.wording) }
            .filter { it.score >= minimum }
            .sortedByDescending { it.score }
            .take(limit)
    }

    /** 条文的白话说明答不答得上，加上和常见问法里最接近的那一句像不像。旧版法规库没有常见问法，就只看说明。 */
    private fun meaning(question: String, article: Article): Float {
        val answering = if (shares.plain == 0f) 0f else likeness.answers(question, article.plain)
        val asking = if (shares.asked == 0f) 0f else article.asked.maxOfOrNull { likeness.between(question, it) } ?: answering
        return answering * shares.plain + asking * shares.asked
    }

    /** 白话说明和常见问法各占多大比重，剩下的看用词。取值依据见 evaluation/laws。 */
    data class Shares(val plain: Float = 0.5f, val asked: Float = 0.4f) {
        val wording: Float get() = 1 - plain - asked
    }

    companion object {
        const val MINIMUM = 0.53f
    }
}

/** 问题里的用词有多少也在条文里。越少见的词分量越重：都提到「肖像」，比都提到「可以」说明问题。 */
private class Wording(passages: List<String>) {
    private val passages = passages.map(TextSimilarity::pairs)
    private val spread = this.passages.flatten().groupingBy { it }.eachCount()

    /** 每条条文对上了多少，0 到 1。 */
    fun shared(question: String): List<Float> {
        val asked = TextSimilarity.pairs(question).associateWith(::weight)
        val all = asked.values.sum()
        return passages.map { words -> if (all == 0.0) 0f else (asked.filterKeys { it in words }.values.sum() / all).toFloat() }
    }

    private fun weight(pair: String): Double {
        val containing = spread[pair] ?: 0
        return ln(1 + (passages.size - containing + 0.5) / (containing + 0.5))
    }
}
