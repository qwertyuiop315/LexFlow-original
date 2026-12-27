package com.lexflow.zuoshu.knowledge

import com.lexflow.zuoshu.model.SpeechAct
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** 一类日常事务的办事剧本：要证明什么、有哪些办法、什么情况用哪个。内容在知识包里维护，不写在代码里。 */
@Serializable
data class Playbook(
    val id: String,
    val title: String,
    val summary: String,
    val subject: String,
    val counterparty: String,
    /** 文书里要写的地点在这类事里指什么，如「房屋地址」。用不到的为空。 */
    val place: String? = null,
    val keywords: List<Keyword>,
    @SerialName("promise_examples") val promiseExamples: List<String> = emptyList(),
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
}

@Serializable
data class Keyword(val text: String, val weight: Int)

/** 只问会影响办法选择的事，每个问题都说明为什么要问。 */
@Serializable
data class Question(val id: String, val text: String, val options: List<Choice>, val why: String)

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
    val strength: Strength,
    val kinds: List<EvidenceKind>,
    /** 材料里出现这些词，说明它可能属于这一格。 */
    val hints: List<String> = emptyList(),
    /** 会消失的材料写明原因，用来提醒先保存它。 */
    val perishable: String? = null,
    /** 对方答应的那段聊天默认放进这一格。 */
    @SerialName("holds_promise") val holdsPromise: Boolean = false,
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

    @SerialName("file") FILE("文件"),

    @SerialName("audio") AUDIO("录音"),

    @SerialName("note") NOTE("文字记录"),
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
    /** 由轻到重：1 自己商量，2 书面通知，3 找主管部门，4 调解，5 仲裁或法院。 */
    val stage: Int,
    val action: ActionKind,
    val channel: String? = null,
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
    /** 直接找对方说的。咨询、投诉、调解、起诉找的是别人，不能算「催过对方」。 */
    val direct: Boolean get() = channel == null && action in setOf(ActionKind.MESSAGE, ActionKind.DOCUMENT, ActionKind.CALL)

    /** 赶在某个期限前办了它，就不算过期，如七天退货的期限前在平台提交申请。 */
    fun meets(limit: TimeLimit): Boolean = fit.any { it.score > 0 && it.`when`.limit == limit.id }
}

@Serializable
enum class ActionKind {
    @SerialName("message") MESSAGE,

    @SerialName("document") DOCUMENT,

    @SerialName("call") CALL,

    @SerialName("open") OPEN,

    @SerialName("visit") VISIT,
}

/** 一条打分规则。[because] 会原样展示给用户，说明为什么推荐或不推荐。 */
@Serializable
data class FitRule(val `when`: Condition, val score: Int, val because: String)

@Serializable
data class TimeLimit(
    val id: String,
    val title: String,
    val from: StartPoint,
    val years: Int = 0,
    val months: Int = 0,
    val days: Int = 0,
    val laws: List<String> = emptyList(),
    val note: String? = null,
    /** 出现这些情况时期限重新计算。 */
    @SerialName("restarts_on") val restartsOn: List<Restart> = emptyList(),
)

@Serializable
enum class StartPoint(val label: String) {
    @SerialName("due_date") DUE_DATE("说好的日子"),

    @SerialName("purchase_date") PURCHASE_DATE("付款那天"),

    @SerialName("received_date") RECEIVED_DATE("签收那天"),

    @SerialName("end_date") END_DATE("不干了那天"),

    @SerialName("aware_date") AWARE_DATE("知道权益受损那天"),
}

@Serializable
enum class Restart(val label: String) {
    @SerialName("demand") DEMAND("你催过"),

    @SerialName("agree") AGREE("对方答应过"),

    @SerialName("pay_part") PAY_PART("对方给过一部分"),
}

@Serializable
data class DraftTemplate(val id: String, val title: String, val form: DraftForm, val tones: Map<Tone, String>)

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
data class ReplyGuide(val act: SpeechAct, val meaning: String, val advice: String, val suggest: String? = null)
