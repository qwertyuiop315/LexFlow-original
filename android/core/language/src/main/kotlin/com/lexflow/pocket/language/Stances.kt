package com.lexflow.pocket.language

import com.lexflow.pocket.model.Stance

/** 对一段回复的判断，连同依据和把握。 */
data class StanceJudgement(val stance: Stance, val confidence: Float, val reasons: List<String>)

/** 判断平台、商家或发布者的回复是什么态度。只靠线索的实现在这里，结合句向量的在 semantics 模块。 */
fun interface StanceClassifier {
    fun judge(text: String): StanceJudgement
}

/** 按线索打分：每条线索写明看到了什么，得分最高的态度胜出。分数接近时把握就低，交给用户判断。 */
object StanceCues : StanceClassifier {
    private class Cue(val stance: Stance, val weight: Float, pattern: String, val because: String) {
        val regex = Regex(pattern)
    }

    private const val DO = "(?:删|下架|退|撤|处理|屏蔽|封|赔|道歉|更正|改|换|受理|支持|通过)"

    /** 明说不办的事放在前面讲的：「赔偿我们不考虑」。 */
    private const val NO_WAY = "(?:不(?:考虑|赔|退|删|换|处理|道歉|同意|接受|行|可能|谈)|免谈|没得谈|没法|别想)"
    private const val REST = "(?:别的|其他|其它|其余|剩下的|另外的)(?![^。]{0,6}[也都])"

    /** 一半答应、一半不答应。先看这一条，不然「只删这条，不赔」会当成拒绝，「先下架，别的过几天再说」会当成让你等。 */
    private val HALF =
        listOf(
            """(?:先|只(?!有|要))[^，。,.不没]{0,12}$DO[^。]{0,16}(?:$REST|$NO_WAY)""",
            """(?:已经?|可以|同意)[^，。,.不没]{0,10}$DO[^。]{0,12}(?:但|不过|$REST|赔偿|退款|道歉)[^。]{0,8}$NO_WAY""",
            """$NO_WAY[^。]{0,10}(?:只能?|最多|顶多)[^，。,.不没]{0,8}$DO""",
        ).joinToString("|")

    private val CUES =
        listOf(
            Cue(Stance.PARTIAL, 3.9f, HALF, "只答应一部分，别的没答应"),
            Cue(Stance.DONE, 3.4f, """已经?(?:为您|给您|帮您|被)?(?:删|下架|处理(?![中不])|屏蔽|封禁|封号|撤下|退款|退回|原路退|整改|更正)|(?:删|撤|改|退)(?:掉|好|除|下来)?了(?!吗|没)|处理完(?:毕|成|了)|退款成功|已到账""", "说已经办了"),
            Cue(Stance.REFUSE, 3.6f, """不予(?:受理|处理|退款|支持|赔)|驳回|拒绝|(?:不会?|不能|不给|不可以|没法|无法|概不)(?!用|再)[^，。,.]{0,6}$DO|不支持[^，。,.]{0,8}(?:退|赔|换)|(?:申诉|投诉|申请)[^，。,.]{0,4}(?:失败|不通过|未通过|不成立)|(?:随便|尽管)你?(?:去)?(?:告|投诉|举报)|没门|想得美|(?:赔偿?|退款|退货|道歉|补偿|删除|下架)[^，。,.]{0,6}$NO_WAY""", "明确说了不办"),
            Cue(Stance.DENY, 3.4f, """(?:未|没有?)(?:发现|查到|检测到|构成)[^，。,.]{0,8}(?:违规|侵权|异常|问题)|不(?:构成|属于|存在|算)[^，。,.]{0,6}(?:侵权|违规|问题|造假)|(?:不是|没有?用|没使用)[^，。,.]{0,6}(?:AI|人工智能|合成|假的|P的)|(?:真实|本人|自己)(?:拍摄|拍的|录的|原创)|就是实拍|(?:与|跟|和)(?:我|本|我们|平台)[^，。,.]{0,3}无关|认错人""", "不承认有这回事"),
            Cue(Stance.PARTIAL, 3.2f, """(?:只能|最多|仅支持|仅能|顶多)[^，。,.]{0,10}(?:退|赔|补|打码|删|下架|优惠券)|(?:部分|一半)(?:退款|删除|赔偿)|打(?:个)?码|(?:补偿|赠送|送)[^，。,.]{0,8}(?:券|红包|积分)|折中""", "只答应一部分"),
            Cue(Stance.ASK_MORE, 3.6f, """(?:请|需要?|麻烦|烦请)(?:您|你)?[^，。,.]{0,6}(?:提供|补充|上传|提交|出示|发(?:一?下|送)?)[^，。,.]{0,14}|材料不(?:全|足|齐|完整)|补(?:充|交|正)[^，。,.]{0,6}(?:材料|资料|证明|信息)|(?:权属|身份|授权|购买)(?:证明|凭证)""", "要你补东西"),
            Cue(Stance.AGREE, 3.0f, """(?:会|将|马上|这就|立即|尽快|今天|明天|稍后)(?:为您|给您|帮您|把)?[^，。,.不没]{0,8}$DO|同意[^，。,.]{0,6}(?:退|赔|删|处理)|(?:审核|申请|投诉)(?:已)?(?:通过|成立)|可以(?:给|为|帮)?(?:您|你)?$DO""", "答应去办"),
            Cue(Stance.DELAY, 2.6f, """(?:\d+|[一二三五七几十]+)[-—~至到]?\d*\s*(?:个)?(?:工作日|小时|天)[^，。,.]{0,6}(?:内|回复|答复|处理)?|耐心(?:等|等待)|稍等|再等|核实中|审核中|(?:正在|还在)(?:处理|核实|审核|排队|调查)|(?:反馈|转交|上报|升级)(?:给|到|至)?[^，。,.]{0,6}(?:部门|专员|团队|同事)""", "让你等，没说结果"),
        )

    override fun judge(text: String): StanceJudgement {
        val hits = CUES.filter { it.regex.containsMatchIn(text) }.sortedByDescending { it.weight }
        val best = hits.firstOrNull() ?: return StanceJudgement(Stance.INFORM, 0.2f, listOf("没看出明确的态度"))
        val second = hits.getOrNull(1)?.weight ?: 0f
        return StanceJudgement(best.stance, (best.weight - second * SECOND_PENALTY) / (best.weight + 1), listOf(best.because))
    }

    private const val SECOND_PENALTY = 0.5f
}
