package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.ActionOption
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.Moment
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** 一份材料。文件本身加密存放，这里只记指纹、来源、识别出的文字和鉴别结果。 */
@Serializable
data class Evidence(
    val id: String,
    val title: String,
    val kind: EvidenceKind,
    /** 从哪个应用来的。 */
    val origin: String,
    val arrival: Arrival = Arrival.SHARED,
    val sha256: String? = null,
    val file: String? = null,
    /** 列表里显示的小图，也按指纹加密存放。声音和文字没有。 */
    val preview: String? = null,
    val text: String? = null,
    /** 聊天截图里出现的称呼：聊天标题和群里的昵称。出手机前要换成代号。 */
    val people: List<String> = emptyList(),
    val happenedAt: Moment? = null,
    val inspection: Inspection? = null,
)

/** 工作台对一份材料的复核。[sha256] 是复核时那个文件的指纹，和手机上的一致才收。 */
@Serializable
data class Review(
    val material: String,
    val sha256: String,
    val verdict: Verdict,
    val cards: List<EvidenceCard>,
    val engine: List<String> = emptyList(),
    val note: String? = null,
)

/** 对方的一次回复。 */
@Serializable
data class Reply(
    val id: String,
    val text: String,
    val act: Stance,
    val receivedOn: Day,
    val evidence: String? = null,
)

/** 一份文稿。[basis] 记下写稿时用到的事实，事实变了就知道稿子过期了。 */
@Serializable
data class Draft(
    val id: String,
    val template: String,
    val title: String,
    val tone: Tone,
    val text: String,
    val basis: Map<String, String> = emptyMap(),
    val laws: List<String> = emptyList(),
    val editedByUser: Boolean = false,
)

/** 办了一步：等几天、是不是直接找对方，都照剧本来。 */
fun ActionOption.taken(on: Day, via: String, draft: Draft? = null) =
    MatterEvent.ActionTaken(
        option = id,
        on = on,
        via = via,
        draft = draft?.id,
        digest = draft?.let { sha256(it.text.toByteArray()) },
        waitUntil = if (waitDays > 0) on.plusDays(waitDays.toLong()) else null,
        direct = direct,
    )

@Serializable
enum class Outcome(val label: String) {
    @SerialName("solved") SOLVED("解决了"),

    @SerialName("agreed") AGREED("谈妥了"),

    @SerialName("dropped") DROPPED("不追了"),
}

/**
 * 从送检到了结，发生过什么。
 *
 * 只追加、不修改：现在是什么状态，由这些记录推出来。这样每个结论都能追到是哪一步得来的，
 * 新情况出现时也能算出「和之前比，变了什么」。
 */
@Serializable
sealed interface MatterEvent {
    /** 收下一份内容。[playbook] 为空表示只是看看，还没有要办的事。 */
    @Serializable
    @SerialName("opened")
    data class Opened(val title: String, val playbook: String? = null, val counterpart: String? = null) : MatterEvent

    /** 用户说清了这件事和自己有什么关系。换一类处境也用它。 */
    @Serializable
    @SerialName("situation-chosen")
    data class SituationChosen(val playbook: String, val title: String) : MatterEvent

    @Serializable
    @SerialName("evidence-added")
    data class EvidenceAdded(val evidence: Evidence) : MatterEvent

    /** 重新鉴别了一次，比如换了新版规则。 */
    @Serializable
    @SerialName("inspected")
    data class Inspected(val evidence: String, val inspection: Inspection) : MatterEvent

    @Serializable
    @SerialName("evidence-placed")
    data class EvidencePlaced(val evidence: String, val element: String, val slot: String) : MatterEvent

    /** 放错了格子，从这一格拿出来。材料还在。 */
    @Serializable
    @SerialName("evidence-taken-out")
    data class EvidenceTakenOut(val evidence: String, val element: String, val slot: String) : MatterEvent

    @Serializable
    @SerialName("evidence-removed")
    data class EvidenceRemoved(val evidence: String) : MatterEvent

    /** 哪些证据卡可以写进文书，由用户定。 */
    @Serializable
    @SerialName("cards-adopted")
    data class CardsAdopted(val evidence: String, val cards: Set<String>) : MatterEvent

    /** 用户说这份材料拿不到，以后不再催着补。 */
    @Serializable
    @SerialName("slot-skipped")
    data class SlotSkipped(val element: String, val slot: String) : MatterEvent

    @Serializable
    @SerialName("question-answered")
    data class QuestionAnswered(val question: String, val choice: String) : MatterEvent

    /** 办这件事要用到的一个事实。金额写成元，日期写成 2026-12-27。 */
    @Serializable
    @SerialName("fact-noted")
    data class FactNoted(val fact: String, val value: String) : MatterEvent

    /** 对方怎么称呼，如某个账号、某家店。 */
    @Serializable
    @SerialName("counterpart-named")
    data class CounterpartNamed(val name: String) : MatterEvent

    @Serializable
    @SerialName("draft-saved")
    data class DraftSaved(val draft: Draft) : MatterEvent

    /** 用户确认并执行了一步。[digest] 是发出内容的指纹，[direct] 表示直接找对方说的。 */
    @Serializable
    @SerialName("action-taken")
    data class ActionTaken(
        val option: String,
        val on: Day,
        val via: String,
        val draft: String? = null,
        val digest: String? = null,
        val waitUntil: Day? = null,
        val direct: Boolean = false,
    ) : MatterEvent

    @Serializable
    @SerialName("reply-received")
    data class ReplyReceived(val reply: Reply) : MatterEvent

    @Serializable
    @SerialName("handed-off")
    data class HandedOff(val to: String, val digest: String) : MatterEvent

    @Serializable
    @SerialName("advice-received")
    data class AdviceReceived(val from: String, val text: String, val laws: List<String> = emptyList(), val reviews: List<Review> = emptyList()) : MatterEvent

    @Serializable
    @SerialName("snoozed")
    data class Snoozed(val until: Day) : MatterEvent

    @Serializable
    @SerialName("settled")
    data class Settled(val outcome: Outcome, val on: Day, val note: String? = null) : MatterEvent

    @Serializable
    @SerialName("reopened")
    data object Reopened : MatterEvent
}
