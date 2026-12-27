package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.ActionOption
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.StartPoint
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.model.Certainty
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Moment
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.SpeechAct
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** 用户核对过的一个承诺。[quote] 是对方原话，之后所有文稿引用的都是它。 */
@Serializable
data class Promise(
    val id: String,
    val by: Speaker,
    val what: String,
    val amount: Money? = null,
    val due: Day? = null,
    val duePhrase: String? = null,
    val certainty: Certainty = Certainty.EXACT,
    val quote: String? = null,
    val saidAt: Moment? = null,
    val condition: String? = null,
    val partial: Boolean = false,
    val evidence: String? = null,
)

/** 一份材料。文件本身加密存放，这里只记指纹、来源和识别出的文字。 */
@Serializable
data class Evidence(
    val id: String,
    val title: String,
    val kind: EvidenceKind,
    val origin: String,
    val sha256: String? = null,
    val file: String? = null,
    val text: String? = null,
    val happenedAt: Moment? = null,
)

/** 对方的一次回复。 */
@Serializable
data class Reply(
    val id: String,
    val text: String,
    val act: SpeechAct,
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
    @SerialName("kept") KEPT("已兑现"),

    @SerialName("agreed") AGREED("谈妥了"),

    @SerialName("dropped") DROPPED("不追了"),
}

/**
 * 一件事从头到尾发生过什么。
 *
 * 只追加、不修改：现在是什么状态，由这些记录推出来。这样每个结论都能追到是哪一步得来的，
 * 新情况出现时也能算出「和之前比，变了什么」。
 */
@Serializable
sealed interface MatterEvent {
    @Serializable
    @SerialName("opened")
    data class Opened(val title: String, val counterpart: String, val playbook: String) : MatterEvent

    @Serializable
    @SerialName("promise-recorded")
    data class PromiseRecorded(val promise: Promise) : MatterEvent

    @Serializable
    @SerialName("promise-corrected")
    data class PromiseCorrected(val promise: Promise) : MatterEvent

    @Serializable
    @SerialName("payment-received")
    data class PaymentReceived(val amount: Money, val on: Day, val evidence: String? = null) : MatterEvent

    @Serializable
    @SerialName("evidence-added")
    data class EvidenceAdded(val evidence: Evidence) : MatterEvent

    @Serializable
    @SerialName("evidence-placed")
    data class EvidencePlaced(val evidence: String, val element: String, val slot: String) : MatterEvent

    @Serializable
    @SerialName("evidence-removed")
    data class EvidenceRemoved(val evidence: String) : MatterEvent

    /** 用户说这份材料拿不到，以后不再催着补。 */
    @Serializable
    @SerialName("slot-skipped")
    data class SlotSkipped(val element: String, val slot: String) : MatterEvent

    @Serializable
    @SerialName("question-answered")
    data class QuestionAnswered(val question: String, val choice: String) : MatterEvent

    @Serializable
    @SerialName("date-noted")
    data class DateNoted(val point: StartPoint, val day: Day) : MatterEvent

    /** 这件事发生在哪里，如租的房子、干活的店。文书里要写。 */
    @Serializable
    @SerialName("place-noted")
    data class PlaceNoted(val place: String) : MatterEvent

    @Serializable
    @SerialName("playbook-changed")
    data class PlaybookChanged(val playbook: String) : MatterEvent

    /** 没兑现，开始处理。 */
    @Serializable
    @SerialName("pursuit-started")
    data object PursuitStarted : MatterEvent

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
        val direct: Boolean = true,
    ) : MatterEvent

    @Serializable
    @SerialName("reply-received")
    data class ReplyReceived(val reply: Reply) : MatterEvent

    @Serializable
    @SerialName("handed-off")
    data class HandedOff(val to: String, val digest: String) : MatterEvent

    @Serializable
    @SerialName("advice-received")
    data class AdviceReceived(val from: String, val text: String, val laws: List<String> = emptyList()) : MatterEvent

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
