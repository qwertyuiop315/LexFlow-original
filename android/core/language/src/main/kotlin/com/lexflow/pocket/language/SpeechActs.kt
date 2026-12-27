package com.lexflow.pocket.language

import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.SpeechAct

/** 判断一句话时能看到的上下文。 */
data class Utterance(
    val text: String,
    val speaker: Speaker,
    /** 紧挨着的、另一方说的上一句话。 */
    val previousFromOther: String? = null,
)

/** 对一句话的判断，连同依据和把握。 */
data class ActJudgement(val act: SpeechAct, val confidence: Float, val reasons: List<String>)

/** 判断一句话的作用。只靠线索的实现在这里，结合句向量模型的实现在 semantics 模块。 */
fun interface ActClassifier {
    fun judge(utterance: Utterance): ActJudgement
}

/**
 * 按线索打分的判断方法。
 *
 * 每条线索写明「看到了什么、说明什么」，得分最高的作用胜出，
 * 命中的线索原样展示给用户。分数接近时把握就低，交给用户判断。
 */
object CueClassifier : ActClassifier {
    private class Cue(
        val act: SpeechAct,
        val weight: Float,
        pattern: String,
        val because: String,
        val speaker: Speaker? = null,
    ) {
        val regex = Regex(pattern)
    }

    private const val DO = "(?:退|转|付|给|补|还|发|打|寄|送|修|换|赔|结|处理|安排|办|解决|搞定|弄好|交|汇)"
    /** 「一分不少」「不过」「不用」「不急」里的「不」不是在拒绝。 */
    private const val NOT = "(?:不(?![少差过用急])|没法|无法|没办法|别想|概不|拒绝)"
    private const val REFUSING = "$NOT[^，。,.好]{0,6}(?:退|给|付|赔|转|还|补|换|处理|办|结)(?!意思)"
    private const val CANNOT = "(?:退|给|办|赔|换|转|付|还|发|打|结)不了"
    private val ACTION = Regex(DO)
    private val REFUSES = Regex("$REFUSING|$CANNOT")
    private val CLAUSE_END = Regex("""[，,。；;！!\s]""")

    private val QUESTION =
        Regex("""[?？]|[吗嘛么呢]\s*$|什么时候|啥时候|啥时|几时|几号|哪天|多久|多会儿|怎么|为什么|为啥|凭什么|能不能|可不可以|可以不|行不行|是不是|有没有|多少|(.)没\1""")
    /** 「给不给」「还不还」是在追问，不是在拒绝。 */
    private val EITHER_OR = Regex("""([退转付给还赔发补办结换])不\1""")
    private val ASKS_WHEN = Regex("""什么时候|啥时候|啥时|几时|几号|哪天|多久|多会儿|何时""")
    private val TOPIC = Regex("""$DO|钱|款|押金|工资|费|账|货|卡""")
    private val DOUBLE_NEGATIVE = Regex("""(?:没说|不是|又不是|不会|哪能|怎么会)[^，。,.]{0,3}(?:不|赖|少|跑)""")
    private val YOU_TO_ME = Regex("""(?<![给帮替为跟和])(?:你|您)[^，。,.]{0,12}$DO|$DO(?:给|到|回)?(?:一下)?我""")
    private val DO_SOMETHING_WITH = Regex("""把[^，。,.]{1,14}$DO""")
    private val ME_TO_YOU = Regex("""$DO(?:给|到|回)?(?:您|你)|(?:给|帮|替|为)(?:您|你)[^，。,.]{0,10}$DO|(?:我|我们|咱|这边)(?!说)[^，。,.你您]{0,12}$DO""")
    /** 「你把钥匙寄回来我就退你」：有前提，但确实答应了。 */
    private val CONDITIONAL = Regex("""(?:(?:你|您)[^。.]{2,24}|(?:没(?:啥|什么)?问题|[验查看](?:完|过|收)|收到)[^。.]{0,8})(?:就|再|才|马上)(?!$NOT)[^，。,.不]{0,6}$DO""")

    /** 对方开头就说「你把……」「你先……」，是在提要求。 */
    private val OTHER_ASKS = Regex("""^(?:那|就)?(?:你|您)(?:先|得|要|自己|现在)?把""")
    /** 「你先把钥匙还回来，验完房打给你」：前半句是条件，后半句才是答应的事。 */
    private val THEN_FOR_YOU = Regex("""[，,。；;\s](?:(?!$NOT)[^，。,.；;])*?(?:$DO(?:给|到|回)(?:您|你)|给(?:您|你)[^，。,.；;不没]{0,8}$DO)(?!了?[吗没])""")
    /** 「发了工资就还」「该还了吧」里的「了」不表示已经办完。 */
    private val DONE = Regex("""已经?[^，。,.]{0,6}$DO|(?<![该要得快])$DO(?:过去|出去|给你|你)?了(?!吗|没|吧|工资|薪|钱)|到账|查收""")
    /** 「你上次说……」「说好周五退的」：提醒对方以前答应过，不是自己在答应。 */
    private val QUOTES_PROMISE =
        Regex(
            """你(?:上次|之前|当时|当初|那天|昨天|明明|不是|自己)?[^，。,.]{0,3}(?:说|答应|承诺|保证)|""" +
                """(?:说|讲|谈|约)好(?:了|的)?[^。！!]{0,16}(?:的|吗|呢|没)|(?:上次|之前|当时|当初|那天|明明)[^，。,.我跟和给向]{0,3}(?:说|答应|承诺|保证)""",
        )
    /** 「得看上面怎么定」「不知道什么时候批」：带疑问词，但不是在提问。 */
    private val INDIRECT = Regex("""(?:得|要|不)(?:先)?(?:看|问|等|听|知道|清楚|确定|好说)[^，。,.?？]{0,10}(?:怎么|什么时候|啥时候|多久|哪天|几号|多少)[^?？吗呢]*$""")
    /** 「再给我几天」是请你宽限，不是要东西。 */
    private const val A_FEW_DAYS = "(?:[几两]天|一?[点些]时间|时间)"
    /** 只说会跟进、已经登记，没有说会给什么、哪天给。 */
    private const val FOLLOWING_UP =
        "(?:稍后|后续|随后|会有|会安排|安排)[^，。,.]{0,6}(?:专员|专人|同事|客服|工作人员)|(?:登记|反馈|上报|备注|记录|升级)(?:上去|给)?[^，。,.]{0,4}了|(?:帮|给|为)(?:您|你)(?:催|反馈|登记|记录|备注|上报|问)"
    private val FOLLOWS_UP = Regex(FOLLOWING_UP)

    private val CUES =
        listOf(
            Cue(SpeechAct.REFUSE, 3.2f, REFUSING, "明确说了不做"),
            Cue(SpeechAct.REFUSE, 3.2f, """$CANNOT|没门|想得美|免谈|想都别想|(?:随便)?你?去告|爱(?:咋|怎么)[^，。]{0,3}(?:咋|怎么)|概不退|门都没有""", "语气是拒绝"),
            Cue(SpeechAct.PARTIAL, 3.4f, """扣(?:掉|除|下|你|了)?[^，。,.]{0,8}(?:\d|钱|费|块|元|百|千|金)|(?:从|在)[^，。]{0,6}里扣""", "提到要扣钱"),
            Cue(SpeechAct.PARTIAL, 3.4f, """(?:只能|最多|顶多|只)[^，。,.]{0,4}(?:退|给|付|赔|补|还)|一半|打[\d一二三四五六七八九]折|剩下的?|剩余|一部分|先(?:给|退|付|转|还)[^，。,.]{0,4}\d|分期|抵扣|折算""", "只答应一部分"),
            Cue(SpeechAct.DENY, 3.4f, """没(?:有)?(?:说过|答应过|承诺过|收到过|收过|保证过)|(?:什么时候|啥时候|哪|谁)[^，。]{0,3}(?:说过?|答应|承诺|收过)[^，。]{0,6}(?:了|过|你)|你?记错|没(?:有)?这(?:回|个)?事|胡说|瞎说""", "否认说过或发生过"),
            Cue(SpeechAct.DENY, 3.0f, """不是我(?:们)?(?:的|弄|搞|负责|管|这边)|(?:跟|和|与)我(?:们)?(?:没|无)关|不归我|不关我|我(?:们)?不(?:清楚|知道)(?:这|你说)""", "说与自己无关"),
            Cue(SpeechAct.DELAY, 2.8f, """再等|等(?:等|几天|两天|一等|我(?:回|有|到|忙|问)|通知|老板|财务|审批)|再说|过(?:段|一?阵|些)|缓(?:一|两|几)?(?:缓|天)|宽限|晚(?:几|两)天""", "让你再等，没有说具体哪天"),
            Cue(SpeechAct.DELAY, 2.6f, """手头紧|(?:资金|周转)[^，。]{0,4}(?:紧|难|不开|不过来|困难)|没钱|最近[^，。]{0,4}(?:忙|紧|困难)|(?:走|在)流程|流程[^，。]{0,4}慢|还没(?:批|到账|下来|审)|财务[^，。]{0,6}(?:还没|在|忙|出差)|(?:在|正在)(?:处理|审核|核实|排队|申请)|别催|急什么|催什么""", "说了困难或原因"),
            Cue(SpeechAct.DELAY, 3.8f, """(?:今天|明天|这[几两]天|(?:这个?|本)(?:周|月|星期)|最近|现在|目前|暂时|(?:周[一二三四五六日天末]|[日号天底])之?前)[^，。,.]{0,6}$CANNOT""", "说眼下办不了", Speaker.OTHER),
            Cue(SpeechAct.DELAY, 1.8f, """尽快|回头|到时候|有空|改天|下次""", "没有给出具体日期"),
            Cue(SpeechAct.DELAY, 2.8f, """(?:得|要|需要)(?:先)?(?:看|问|等|听|找|请示)[^，。,.]{0,3}(?:上面|上头|上级|领导|老板|总部|公司|财务|店长|经理|家里)|不(?:知道|清楚|确定)[^，。]{0,4}(?:什么时候|啥时候|哪天|几号|多久)|[说定]不(?:准|好)""", "要等别人决定，或者说不准", Speaker.OTHER),
            Cue(SpeechAct.DELAY, 2.6f, """(?:效益|生意|行情)[^，。]{0,3}(?:不|差|惨)|体谅|担待|谅解|(?:请|多|互相|相互)[^，。]{0,4}理解|[给容]我$A_FEW_DAYS|想(?:想)?办法|凑(?:凑|一下|钱)""", "说了困难，请你再等", Speaker.OTHER),
            Cue(SpeechAct.DELAY, 2.6f, FOLLOWING_UP, "只说会跟进，没有说哪天办好", Speaker.OTHER),
            Cue(SpeechAct.PROMISE, 2.2f, """(?:一定|肯定|保证|绝对|放心|答应你|说话算[话数]|少不了|跑不了|不会(?:少|赖|亏|拖))""", "做了保证"),
            Cue(SpeechAct.PROMISE, 1.8f, """(?<!不)会(?:给|帮|在|按|把|尽快|安排|处理|退|转|付|还|补|发|寄|原路)|将(?:在|于|为您|会)""", "说了会去做"),
            Cue(SpeechAct.ADMIT, 2.6f, """确实|我承认|欠你|是(?:我|我们)[^，。]{0,4}(?:错|忘|没|疏忽|弄|搞)|忘(?:了|记)|是(?:还没|没有?)(?:发|退|给|还|转|结)|是有这(?:回|么)?|(?:押金|定金|学费|钱|款)[^，。]{0,4}(?:收到?了|是收|在我)|(?:收到?了?|收了)[^，。]{0,6}(?:押金|定金|学费|钱|款)""", "承认了发生过的事"),
            Cue(SpeechAct.DEMAND, 2.6f, """请(?!假|客)|麻烦|(?:帮|给)(?:我(?!$A_FEW_DAYS)|忙)[^，。]{0,8}|赶紧|快点|抓紧|必须|应该[^，。]{0,4}(?:退|给|赔|付|补)|要求|希望(?:你|您|贵|能|可以)|催|再不[^，。]{1,10}(?:就|我)""", "要求对方去做"),
            Cue(SpeechAct.DEMAND, 2.0f, """(?:退|还|转|付|给|发|补|结|打)(?:给|到)?(?:一下)?我(?!们?这边|会|再|$A_FEW_DAYS)|提供(?:一下)?|发(?:我|来|一下|过来)|(?:你|您)(?:先|得|要|需要|必须|记得)""", "要对方给东西或办事"),
            Cue(SpeechAct.DEMAND, 2.6f, """该[^，。,.你您]{0,4}$DO(?:了|吧|我|一下)""", "提醒对方该办了", Speaker.ME),
            Cue(SpeechAct.INFORM, 1.2f, """\d|地址|单号|账号|链接|电话|合同|在(?:哪|这|那)|(?:搬|住|到|买|签|付|交)(?:了|完|好|的)""", "说明了具体情况"),
        )

    private val AGREE =
        Regex("""^(?:那|嗯|哦|噢|啊|行|好|可以|没问题|成|中|妥|得|收到|同意|就这样|说定了|一言为定|成交|没意见|ok|okk?|对|是的?|没错|知道了|明白)(?:[吧啊呀哈的了嘞滴呢哒嗯好行，,!！。.~～\s]|可以|没问题|就这样|就这么(?:定|说)|知道|收到|谢谢)*$""", RegexOption.IGNORE_CASE)
    private val CHAT =
        Regex("""^(?:(?:在(?:吗|不在?|么)|你好|您好|哈喽|hello|hi|早(?:上好|安)?|(?:中午|下午|晚上)好|哈+|呵+|嘿+|谢谢?(?:你|您|啦|了)?|多谢|辛苦(?:了|啦)?|抱歉|不好意思|对不起|拜拜?|再见|晚安|新年快乐|亲|在的|\[[^\]]{1,6}])[\s，,。.!！?？~～啊呀哦哈]*)+$""", RegexOption.IGNORE_CASE)

    override fun judge(utterance: Utterance): ActJudgement {
        val original = utterance.text.trim()
        val text = original.replace(EITHER_OR, "$1没$1")
        if (text.isEmpty() || CHAT.matches(text)) return ActJudgement(SpeechAct.CHAT, 0.9f, listOf("寒暄或表情"))
        if (AGREE.matches(text)) return ActJudgement(SpeechAct.AGREE, 0.9f, listOf("简短地表示同意"))

        val scores = linkedMapOf<SpeechAct, Float>()
        val reasons = linkedMapOf<SpeechAct, MutableList<String>>()

        fun add(act: SpeechAct, weight: Float, because: String) {
            scores.merge(act, weight, Float::plus)
            reasons.getOrPut(act, ::mutableListOf) += because
        }

        CUES.filter { (it.speaker == null || it.speaker == utterance.speaker) && it.regex.containsMatchIn(text) }
            .forEach { add(it.act, it.weight, it.because) }
        weighTimeAndDirection(utterance, text, ::add)
        if (DOUBLE_NEGATIVE.containsMatchIn(text)) scores.merge(SpeechAct.REFUSE, -4f, Float::plus)

        // 两个兜底：什么线索都没有时，长句多半在说事，短句多半是闲聊。
        add(SpeechAct.INFORM, if (text.length > 8) 0.9f else 0.4f, "没有明显的承诺、拒绝或要求")
        add(SpeechAct.CHAT, if (text.length > 8) 0.4f else 0.8f, "没有和这件事有关的内容")

        val ranked = scores.entries.sortedByDescending { it.value }
        val (act, best) = ranked[0]
        val second = ranked.getOrNull(1)?.value?.coerceAtLeast(0f) ?: 0f
        return ActJudgement(act, (best - second * SECOND_PENALTY) / (best + 1f), reasons.getValue(act).distinct())
    }

    /** 同一个动词，方向和时间不同，意思就不同：「你周五退我」是催要，「我周五退你」是承诺。 */
    private fun weighTimeAndDirection(utterance: Utterance, text: String, add: (SpeechAct, Float, String) -> Unit) {
        val times = DueDateParser.parse(text, java.time.LocalDate.of(2026, 1, 1))
        val hasDate = times.any { it.bounded }
        val asking = QUESTION.containsMatchIn(text) && !(utterance.speaker == Speaker.OTHER && INDIRECT.containsMatchIn(text))
        // 「你先把钥匙还回来，押金不会退给你」：做什么、不做什么，要按分句看。
        val offered = text.split(CLAUSE_END).filter { !REFUSES.containsMatchIn(it) || DOUBLE_NEGATIVE.containsMatchIn(it) }
        val toYou = offered.any(ME_TO_YOU::containsMatchIn)
        val toMe = YOU_TO_ME.containsMatchIn(text) || !toYou && DO_SOMETHING_WITH.containsMatchIn(text)
        val answersWhen = utterance.previousFromOther?.let(ASKS_WHEN::containsMatchIn) == true
        val quoting = QUOTES_PROMISE.containsMatchIn(text)

        when {
            quoting && utterance.speaker == Speaker.ME -> add(SpeechAct.DEMAND, 3.4f, "在提醒对方以前说过的话")
            asking && TOPIC.containsMatchIn(text) -> add(SpeechAct.DEMAND, 3.0f, "在追问这件事")
            asking -> add(SpeechAct.INFORM, 0.8f, "在提问")
            DONE.containsMatchIn(text) && !hasDate && !FOLLOWS_UP.containsMatchIn(text) -> add(SpeechAct.INFORM, 3.0f, "说已经办了")
            toMe && utterance.speaker == Speaker.ME -> add(SpeechAct.DEMAND, 2.6f, "要对方去做")
            CONDITIONAL.containsMatchIn(text) || OTHER_ASKS.containsMatchIn(text) && THEN_FOR_YOU.containsMatchIn(text) -> add(SpeechAct.PROMISE, 3.6f, "答应了，但有前提")
            OTHER_ASKS.containsMatchIn(text) && !REFUSES.containsMatchIn(text) -> add(SpeechAct.DEMAND, 2.6f, "要你去做")
            hasDate && (toYou || offered.any(ACTION::containsMatchIn)) -> add(SpeechAct.PROMISE, 4.2f, "说了时间，也说了要做的事")
            hasDate && answersWhen -> add(SpeechAct.PROMISE, 4.2f, "回答了你问的时间")
            toYou -> add(SpeechAct.PROMISE, 2.0f, "说了要给你做的事")
            hasDate -> add(SpeechAct.INFORM, 1.4f, "提到了日期")
        }
    }

    private const val SECOND_PENALTY = 0.5f
}
