package com.lexflow.pocket.semantics

import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.StanceClassifier
import com.lexflow.pocket.language.StanceCues
import com.lexflow.pocket.language.StanceJudgement
import com.lexflow.pocket.model.Stance

/**
 * 先按线索判断；线索不够时，看这段回复和哪一类例句意思最接近。
 *
 * 说法列不完，没有命中线索的话靠例句能认出来。增加例句就能认识新说法，不用训练模型。
 * 两种判断都给得出理由：命中了什么线索，或者和哪句例句接近。
 */
class ExampleStances(
    private val likeness: Likeness,
    private val cues: StanceClassifier = StanceCues,
    private val examples: Map<Stance, List<String>> = EXAMPLES,
) : StanceClassifier {
    private class Nearest(val stance: Stance, val example: String, val score: Float)

    override fun judge(text: String): StanceJudgement {
        val byCues = cues.judge(text)
        if (byCues.confidence >= CLEAR || text.isBlank()) return byCues
        val (first, second) = examples.map { (stance, sentences) -> nearest(stance, sentences, text) }.sortedByDescending { it.score }
        val lead = first.score - second.score
        if (first.score < SIMILAR || lead < LEAD) return byCues
        return StanceJudgement(first.stance, (BASE + lead * GAIN).coerceAtMost(HIGHEST), listOf("意思接近「${first.example}」"))
    }

    /** 用最接近的三句取平均，不让某一句碰巧用词相同的例句说了算。 */
    private fun nearest(stance: Stance, sentences: List<String>, text: String): Nearest {
        val ranked = sentences.map { it to likeness.between(text, it) }.sortedByDescending { it.second }.take(3)
        return Nearest(stance, ranked.first().first, ranked.map { it.second }.average().toFloat())
    }

    private companion object {
        const val CLEAR = 0.4f
        const val SIMILAR = 0.55f
        const val LEAD = 0.015f
        const val BASE = 0.4f
        const val GAIN = 2f
        const val HIGHEST = 0.65f

        val EXAMPLES: Map<Stance, List<String>> =
            mapOf(
                Stance.DONE to listOf("视频已经下架了", "您举报的内容已处理", "已经删掉了，不好意思", "退款已原路退回，请查收", "该账号已被封禁"),
                Stance.AGREE to listOf("我马上删掉", "好的，我们会尽快下架这个视频", "同意给您退款", "您的投诉成立，我们将处理", "行，我改过来"),
                Stance.PARTIAL to listOf("只能给您退一半", "我把脸打个码行不行", "可以送您一张优惠券作为补偿", "最多把名字去掉，视频不删"),
                Stance.ASK_MORE to listOf("请上传您的身份证明和权属证明", "麻烦发一下开箱视频", "材料不完整，请补充后重新提交", "需要您提供原图才能核实"),
                Stance.DELAY to listOf("我们正在核实，请耐心等待", "预计三个工作日内答复您", "已经反馈给相关部门了", "再等等吧，最近投诉比较多"),
                Stance.DENY to listOf("经核实未发现违规", "这是我自己拍的，不是 AI", "视频里的人不是你", "我们没有用你的照片", "这不构成侵权"),
                Stance.REFUSE to listOf("您的申请不予受理", "不删，你去告吧", "商品没有问题，不能退款", "申诉不通过", "这个我们处理不了，请自行解决"),
                Stance.INFORM to listOf("您好，请问有什么可以帮您", "这个视频是上周发的", "客服工作时间是九点到十八点", "您可以在个人中心查看进度"),
            )
    }
}
