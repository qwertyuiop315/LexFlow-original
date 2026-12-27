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
    /** 意思占多大比重，其余看用词。取值依据见 evaluation/laws。 */
    private val meaningShare: Float = MEANING_SHARE,
    /** 低于这个分数就当作没找到。 */
    private val minimum: Float = MINIMUM,
) {
    private val articles = pack.lawList.flatMap(pack::articlesOf)
    private val wording = Wording(articles.map { it.plain + it.text })

    fun search(question: String, limit: Int = 5): List<LawHit> {
        val shared = wording.shared(question)
        return articles
            .mapIndexed { index, article -> LawHit(article, likeness.answers(question, article.plain) * meaningShare + shared[index] * (1 - meaningShare)) }
            .filter { it.score >= minimum }
            .sortedByDescending { it.score }
            .take(limit)
    }

    companion object {
        const val MEANING_SHARE = 0.9f
        const val MINIMUM = 0.5f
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
