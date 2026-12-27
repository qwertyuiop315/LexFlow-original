package com.lexflow.pocket.semantics

import com.lexflow.pocket.language.ActClassifier
import com.lexflow.pocket.language.ActJudgement
import com.lexflow.pocket.language.CueClassifier
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.Utterance
import com.lexflow.pocket.model.SpeechAct

/**
 * 先按线索判断；线索不够时，看这句话和哪一类例句意思最接近。
 *
 * 口语说法列不完，「我可没借过你钱」这类没有命中线索的话，靠例句能认出来。
 * 而方向和时间（谁给谁、哪天）句向量分不清，仍以线索为准。
 * 两种判断都给得出理由：命中了什么线索，或者和哪句例句接近。
 */
class ExampleClassifier(
    private val likeness: Likeness,
    private val cues: ActClassifier = CueClassifier,
    private val examples: Map<SpeechAct, List<String>> = SpeechExamples.ALL,
) : ActClassifier {
    private class Nearest(val act: SpeechAct, val example: String, val score: Float)

    override fun judge(utterance: Utterance): ActJudgement {
        val byCues = cues.judge(utterance)
        if (byCues.confidence >= CLEAR || utterance.text.isBlank()) return byCues
        val (first, second) = examples.map { (act, sentences) -> nearest(act, sentences, utterance.text) }.sortedByDescending { it.score }
        val lead = first.score - second.score
        if (first.score < SIMILAR || lead < LEAD) return byCues
        return ActJudgement(first.act, (BASE + lead * GAIN).coerceAtMost(HIGHEST), listOf("意思接近「${first.example}」"))
    }

    /** 用最接近的三句取平均，不让某一句碰巧用词相同的例句说了算。 */
    private fun nearest(act: SpeechAct, sentences: List<String>, text: String): Nearest {
        val ranked = sentences.map { it to likeness.between(text, it) }.sortedByDescending { it.second }.take(3)
        return Nearest(act, ranked.first().first, ranked.map { it.second }.average().toFloat())
    }

    private companion object {
        const val CLEAR = 0.4f
        const val SIMILAR = 0.55f
        const val LEAD = 0.015f
        const val BASE = 0.4f
        const val GAIN = 2f
        const val HIGHEST = 0.65f
    }
}

/** 每一类话的例句。增加例句就能认识新说法，不用重新训练。 */
object SpeechExamples {
    val ALL: Map<SpeechAct, List<String>> =
        mapOf(
            SpeechAct.PROMISE to
                listOf(
                    "我明天把钱转给你", "周五之前一定给你", "放心，下个月发工资就还你", "这两天就给你办好", "月底前肯定退",
                    "晚点我转你", "过几天就打到你卡上", "我会处理好的，你等着收就行", "到时候一起给你结清", "这周内给你弄完",
                ),
            SpeechAct.ADMIT to
                listOf(
                    "是，我还欠你两千块", "这钱确实该退给你", "我知道还没给你，我记着呢", "对，押金是在我这儿", "是我这边忘了",
                    "没错，是少发了", "我承认这事是我没办好", "钱是我借的，不会不认",
                ),
            SpeechAct.DELAY to
                listOf(
                    "再等等吧", "最近手头紧，缓几天", "这阵子太忙了，过段时间再说", "还没批下来，你先别急", "财务还没走完流程",
                    "最近资金周转不开", "等我有空再看", "现在没钱，等等看", "这几天实在顾不上",
                ),
            SpeechAct.REFUSE to
                listOf(
                    "这个钱我不会退", "不可能给你", "按规定不能退", "没有这个说法，退不了", "你爱怎么着怎么着，反正不退",
                    "这事我不管", "合同写了概不退还", "别再找我了", "想都别想",
                ),
            SpeechAct.PARTIAL to
                listOf(
                    "只能退你一半", "扣掉清洁费，剩下的给你", "先给你一千，其他的以后再说", "最多退八百", "要扣三百块违约金",
                    "分几次还你行不行", "先还你一部分", "用掉的部分要按原价扣",
                ),
            SpeechAct.DENY to
                listOf(
                    "我没答应过你", "我什么时候说过要退", "没有这回事", "我不欠你钱", "你记错了吧", "你说的这个跟我没关系", "我没收过你的押金",
                ),
            SpeechAct.DEMAND to
                listOf(
                    "你什么时候把钱还我", "押金麻烦退一下", "工资怎么还没发", "能不能尽快处理", "请你把钱转给我", "你答应我的事办了吗",
                    "再不处理我就要投诉了", "拖了这么久，到底什么时候给",
                ),
            SpeechAct.AGREE to listOf("行，就这么办", "好的，没问题", "可以", "同意", "嗯嗯，听你的", "那就这样定了", "没问题，按你说的办"),
            SpeechAct.INFORM to
                listOf(
                    "房子已经收拾好了", "我今天搬走了", "发票我发你了", "快递已经寄出", "合同在我这里", "上个月 5 号签的合同", "钥匙放在门卫那了",
                ),
            SpeechAct.CHAT to listOf("在吗", "吃饭了吗", "你在干嘛呢", "今天天气真好", "晚安", "周末去哪玩", "谢谢啊", "辛苦了"),
        )
}
