package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.Article
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.SurfaceLikeness

data class LawHit(val article: Article, val score: Float)

/** 用大白话找法条。只在法规库里找，找不到就说找不到，不编造条文。 */
class LawSearch(
    private val pack: KnowledgePack,
    private val likeness: Likeness,
    /** 意思占多大比重，其余看字面。取值依据见 evaluation/laws。 */
    private val meaningShare: Float = MEANING_SHARE,
    /** 低于这个分数就当作没找到。 */
    private val minimum: Float = MINIMUM,
) {
    /** 意思接近说明说的是同一件事，字面相同说明用词就在条文里，两样都看。 */
    fun search(question: String, limit: Int = 5): List<LawHit> =
        pack.lawList.flatMap(pack::articlesOf)
            .map { article ->
                val meaning = likeness.between(question, article.plain)
                val wording = SurfaceLikeness.between(question, article.plain + article.text)
                LawHit(article, meaning * meaningShare + wording * (1 - meaningShare))
            }.filter { it.score >= minimum }
            .sortedByDescending { it.score }
            .take(limit)

    companion object {
        const val MEANING_SHARE = 0.85f
        const val MINIMUM = 0.45f
    }
}
