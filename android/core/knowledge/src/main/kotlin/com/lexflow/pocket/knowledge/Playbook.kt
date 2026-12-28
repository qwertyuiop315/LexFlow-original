package com.lexflow.pocket.knowledge

import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * 一类处境的办事剧本：法律上怎么看、鉴别结果管什么用、要证明什么、有哪些办法。
 *
 * 内容在知识包里维护，不写在代码里。同一份鉴别结果放进不同的处境，分析和建议就不一样。
 */
@Serializable
data class Playbook(
    val id: String,
    /** 用户选处境时看到的说法，如「我的脸或声音被 AI 用了」。 */
    val title: String,
    /** 默认的事项名，如「肖像或声音被盗用」。 */
    val subject: String,
    val summary: String,
    /** 还不知道对方是谁时的称呼，如「发布者」。 */
    val counterparty: String,
    val signals: Signals = Signals(),
    val nature: List<Nature>,
    val roles: List<FindingRole>,
    /** 相近的真实案例的编号。 */
    val cases: List<String> = emptyList(),
    val facts: List<FactField> = emptyList(),
    val questions: List<Question> = emptyList(),
    val elements: List<Element> = emptyList(),
    val positions: List<Position> = emptyList(),
    val options: List<ActionOption> = emptyList(),
    @SerialName("time_limits") val timeLimits: List<TimeLimit> = emptyList(),
    val drafts: List<DraftTemplate> = emptyList(),
    val replies: List<ReplyGuide> = emptyList(),
    val cautions: List<String> = emptyList(),
    val prevention: List<String> = emptyList(),
) {
    fun option(id: String): ActionOption? = options.find { it.id == id }

    fun draft(id: String): DraftTemplate? = drafts.find { it.id == id }

    fun element(id: String): Element? = elements.find { it.id == id }

    fun fact(id: String): FactField? = facts.find { it.id == id }

    /** 这样的鉴别结论在这类事里起什么作用。 */
    fun role(verdict: Verdict): FindingRole? = roles.find { verdict in it.verdicts }
}

/** 什么样的内容可能属于这一类处境，只用来给选项排序，最后由用户选。 */
@Serializable
data class Signals(val keywords: List<Keyword> = emptyList(), val media: Map<Media, Int> = emptyMap(), val ploys: Map<Ploy, Int> = emptyMap())

@Serializable
data class Keyword(val text: String, val weight: Int)

/** 法律上怎么看这件事的一个方面。写了 [when] 的，情况符合才显示。 */
@Serializable
data class Nature(val title: String, val text: String, val laws: List<String> = emptyList(), val `when`: Condition? = null)

/** 鉴别结果在这件事里能起什么作用、起不到什么作用，按结论分开写。 */
@Serializable
data class FindingRole(val verdicts: List<Verdict>, val title: String, val text: String, val laws: List<String> = emptyList())

/** 办这件事要用到的一个事实。写稿、算期限、给办法排序都从这里取。[other] 表示问的多半就是对方。 */
@Serializable
data class FactField(val id: String, val label: String, val kind: FactKind, val why: String, val hint: String? = null, val holds: Holds? = null, val other: Boolean = false)

/** 填的是谁的名字或者哪个账号。出手机前整个换成代号，光看写法认不出来。 */
@Serializable
enum class Holds {
    @SerialName("person") PERSON,

    @SerialName("account") ACCOUNT,
}

@Serializable
enum class FactKind {
    @SerialName("text") TEXT,

    @SerialName("money") MONEY,

    @SerialName("date") DATE,

    @SerialName("link") LINK,
}

/** 只问会影响办法选择的事，每个问题都说明为什么要问。 */
@Serializable
data class Question(
    val id: String,
    val text: String,
    val options: List<Choice>,
    val why: String,
    /** 不问清楚就给不出靠谱的办法，所以一开始就问，如「钱转出去了吗」。 */
    val first: Boolean = false,
)

@Serializable
data class Choice(val id: String, val label: String)

/** 要让人相信的一个事实，以及哪些材料能说明它。 */
@Serializable
data class Element(
    val id: String,
    val title: String,
    val why: String,
    val weight: Int,
    val laws: List<String> = emptyList(),
    val evidence: List<EvidenceSlot>,
)

@Serializable
data class EvidenceSlot(
    val id: String,
    val title: String,
    val how: String,
    /** 收鉴别结果的那一格，力度随结论变，这里写的是上限。 */
    val strength: Strength,
    val kinds: List<EvidenceKind>,
    /** 材料里出现这些词，说明它可能属于这一格。 */
    val hints: List<String> = emptyList(),
    /** 会消失的材料写明原因，用来提醒先保存它。 */
    val perishable: String? = null,
)

/** 证明力度。[share] 用来估算齐全程度，不代表法院会怎么认定。 */
@Serializable
enum class Strength(val share: Double, val label: String) {
    @SerialName("strong") STRONG(0.85, "有力"),

    @SerialName("medium") MEDIUM(0.6, "一般"),

    @SerialName("weak") WEAK(0.3, "较弱"),
}

@Serializable
enum class EvidenceKind(val label: String) {
    @SerialName("screenshot") SCREENSHOT("截图"),

    @SerialName("photo") PHOTO("照片"),

    @SerialName("video") VIDEO("视频"),

    @SerialName("audio") AUDIO("录音"),

    @SerialName("file") FILE("文件"),

    @SerialName("note") NOTE("文字记录"),

    /** 不是另外的材料，而是对某份材料的鉴别结果。 */
    @SerialName("finding") FINDING("鉴别结果"),
}

@Serializable
data class Position(
    val id: String,
    val title: String,
    val requires: List<String> = emptyList(),
    val laws: List<String> = emptyList(),
    val note: String? = null,
)

@Serializable
data class ActionOption(
    val id: String,
    val title: String,
    /** 由轻到重：0 先止损，1 自己核实或沟通，2 书面通知，3 平台、主管部门或报警，4 调解，5 法院。 */
    val stage: Int,
    val action: ActionKind,
    val channel: String? = null,
    /** 直接找对方说的。咨询、投诉、报警找的是别人，不能算「通知过对方」。 */
    val direct: Boolean = false,
    val cost: String,
    val effort: String,
    @SerialName("wait_days") val waitDays: Int,
    val laws: List<String> = emptyList(),
    val draft: String? = null,
    val steps: List<String> = emptyList(),
    val pros: List<String> = emptyList(),
    val cons: List<String> = emptyList(),
    val fit: List<FitRule> = emptyList(),
) {
    /** 赶在某个期限前办了它，就不算过期，如七天退货的期限前在平台提交申请。 */
    fun meets(limit: TimeLimit): Boolean = fit.any { it.score > 0 && it.`when`.limit == limit.id }
}

@Serializable
enum class ActionKind {
    /** 先做或先不做一件事，如停下别转钱。 */
    @SerialName("hold") HOLD,

    /** 把会消失的材料存下来。 */
    @SerialName("keep") KEEP,

    @SerialName("message") MESSAGE,

    @SerialName("document") DOCUMENT,

    @SerialName("call") CALL,

    @SerialName("open") OPEN,

    @SerialName("visit") VISIT,

    /** 加密交给电脑上的工作台复核。 */
    @SerialName("review") REVIEW,
}

/** 一条打分规则。[because] 会原样展示给用户，说明为什么推荐或不推荐。 */
@Serializable
data class FitRule(val `when`: Condition, val score: Int, val because: String)

@Serializable
data class TimeLimit(
    val id: String,
    val title: String,
    /** 从哪个事实（[FactField]）的日期起算。 */
    val from: String,
    val years: Int = 0,
    val months: Int = 0,
    val days: Int = 0,
    val laws: List<String> = emptyList(),
    val note: String? = null,
    /** 出现这些情况时期限重新计算。 */
    @SerialName("restarts_on") val restartsOn: List<Restart> = emptyList(),
)

@Serializable
enum class Restart(val label: String) {
    @SerialName("demand") DEMAND("你向对方提过要求"),

    @SerialName("agree") AGREE("对方答应过处理"),
}

/** [laws] 是这份文书本身要引的条文，比如给平台的通知要引「通知以后平台必须处理」那一条。 */
@Serializable
data class DraftTemplate(val id: String, val title: String, val form: DraftForm, val tones: Map<Tone, String>, val laws: List<String> = emptyList())

@Serializable
enum class DraftForm {
    @SerialName("message") MESSAGE,

    @SerialName("document") DOCUMENT,

    @SerialName("call-script") CALL_SCRIPT,
}

@Serializable
enum class Tone(val label: String) {
    @SerialName("gentle") GENTLE("客气"),

    @SerialName("firm") FIRM("坚决"),
}

@Serializable
data class ReplyGuide(val act: Stance, val meaning: String, val advice: String, val suggest: String? = null)
