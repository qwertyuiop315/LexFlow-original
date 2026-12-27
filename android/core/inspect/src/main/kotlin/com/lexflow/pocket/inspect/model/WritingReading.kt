package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.inspect.Reading
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict
import kotlinx.serialization.Serializable

/** 看写作风格的读数。[hanzi] 是汉字个数，太少就不打分。 */
@Serializable
data class WritingReading(val hanzi: Int, val score: Double?) : Reading {
    override val verdict: Verdict? get() = Scores(listOfNotNull(score)).verdict

    override val cards get() = listOf(card())

    private fun card() =
        EvidenceCard(
            id = "model-writing",
            basis = if (score == null) Basis.QUALITY else Basis.MODEL,
            observation =
                if (score == null) {
                    "只有 $hanzi 个汉字，不到 $LEAST_HANZI 个，没有打分。"
                } else {
                    "看写作风格的模型给了 ${points(score)}。满分 1 分，越高越像 AI 写的。"
                },
            support =
                when {
                    score == null -> "字太少，支持不了任何判断。"
                    verdict == Verdict.CLUES -> "用字和搭配像训练样本里 AI 写的文章，可以作为进一步核实的理由。"
                    verdict == Verdict.NOTHING -> "没看出 AI 写作的痕迹，但这说明不了什么：测试里 AI 写的文章，它只认出约四分之一。"
                    else -> "支持不了任何一边。"
                },
            limit =
                if (score == null) {
                    "短的文字，真人和 AI 写出来没什么两样，光看写法分不出来。"
                } else {
                    "这是模型给的分数，不是概率。问答、法律内容和人机混着写的文章，它基本认不出来。不能说明是谁写的，也不能说明 AI 写了多少。"
                },
        )

    companion object {
        /** 字数太少时用字没有规律可看，门槛和电脑端相同。 */
        const val LEAST_HANZI = 80
    }
}
