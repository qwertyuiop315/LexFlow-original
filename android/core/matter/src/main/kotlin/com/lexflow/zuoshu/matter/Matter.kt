package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.StartPoint
import com.lexflow.zuoshu.model.Day
import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.model.SpeechAct
import com.lexflow.zuoshu.model.Timestamp

/** 事情走到哪一步了。 */
enum class Phase(val label: String) {
    NO_DATE("没说日期"),
    WAITING("等兑现"),
    DUE_TODAY("今天到期"),
    OVERDUE("到期没兑现"),
    WORKING("在办"),
    CLOSED("了结"),
}

data class Placement(val evidence: String, val element: String, val slot: String)

/** 一件事现在的样子，全部由记录推出来，本身不存盘。 */
data class Matter(
    val id: String,
    val title: String = "",
    val counterpart: String = "",
    val playbook: String = "",
    val openedAt: Timestamp? = null,
    val updatedAt: Timestamp? = null,
    val promises: List<Promise> = emptyList(),
    val payments: List<MatterEvent.PaymentReceived> = emptyList(),
    val evidence: List<Evidence> = emptyList(),
    val placements: Set<Placement> = emptySet(),
    /** 用户说拿不到的材料，按「要件/格子」记。 */
    val skipped: Set<Pair<String, String>> = emptySet(),
    val answers: Map<String, String> = emptyMap(),
    val dates: Map<StartPoint, Day> = emptyMap(),
    /** 事情发生的地方。 */
    val place: String? = null,
    val drafts: List<Draft> = emptyList(),
    val actions: List<MatterEvent.ActionTaken> = emptyList(),
    val replies: List<Reply> = emptyList(),
    /** 上一次行动时已经看过几条回复；多出来的就是还没应对的。 */
    val repliesAnswered: Int = 0,
    val advice: List<MatterEvent.AdviceReceived> = emptyList(),
    val pursuing: Boolean = false,
    val snoozedUntil: Day? = null,
    val outcome: MatterEvent.Settled? = null,
) {
    /** 眼下要对的那个承诺：对方最近一次答应的。 */
    val promise: Promise? get() = promises.lastOrNull { it.by == Speaker.OTHER } ?: promises.lastOrNull()

    /** 最初说好的金额。对方后来只肯给一部分时，这个数不变，由用户决定接不接受。 */
    val amount: Money? get() = promises.firstOrNull { it.amount != null && !it.partial }?.amount ?: promise?.amount

    val received: Money get() = payments.fold(Money.ZERO) { total, payment -> total + payment.amount }

    /** 还差多少。没说过金额时为空。 */
    val outstanding: Money? get() = amount?.let { if (it > received) it - received else Money.ZERO }

    val due: Day? get() = promise?.due
    val unansweredReply: Reply? get() = replies.lastOrNull().takeIf { replies.size > repliesAnswered }
    val lastReply: Reply? get() = replies.lastOrNull()

    /** 最近办的、要等结果的那一步。只是去打听的不算。 */
    val pending: MatterEvent.ActionTaken? get() = actions.lastOrNull { it.waitUntil != null }

    fun phase(today: Day): Phase {
        val due = due
        return when {
            outcome != null -> Phase.CLOSED
            pursuing -> Phase.WORKING
            due == null -> Phase.NO_DATE
            today < due -> Phase.WAITING
            today == due -> Phase.DUE_TODAY
            else -> Phase.OVERDUE
        }
    }

    fun apply(event: MatterEvent, at: Timestamp): Matter =
        when (event) {
            is MatterEvent.Opened -> copy(title = event.title, counterpart = event.counterpart, playbook = event.playbook, openedAt = at)
            // 对方给了新日子，就回到「等兑现」，到那天再看。
            is MatterEvent.PromiseRecorded ->
                copy(promises = promises + event.promise, pursuing = pursuing && event.promise.due == null, snoozedUntil = null)
            is MatterEvent.PromiseCorrected -> copy(promises = promises.map { if (it.id == event.promise.id) event.promise else it })
            is MatterEvent.PaymentReceived -> copy(payments = payments + event)
            is MatterEvent.EvidenceAdded -> copy(evidence = evidence.filter { it.id != event.evidence.id } + event.evidence)
            is MatterEvent.EvidencePlaced -> copy(placements = placements + Placement(event.evidence, event.element, event.slot))
            is MatterEvent.EvidenceRemoved ->
                copy(evidence = evidence.filter { it.id != event.evidence }, placements = placements.filter { it.evidence != event.evidence }.toSet())
            is MatterEvent.SlotSkipped -> copy(skipped = skipped + (event.element to event.slot))
            is MatterEvent.QuestionAnswered -> copy(answers = answers + (event.question to event.choice))
            is MatterEvent.DateNoted -> copy(dates = dates + (event.point to event.day))
            is MatterEvent.PlaceNoted -> copy(place = event.place)
            is MatterEvent.PlaybookChanged -> copy(playbook = event.playbook, placements = emptySet(), skipped = emptySet(), answers = emptyMap())
            is MatterEvent.PursuitStarted -> copy(pursuing = true, snoozedUntil = null)
            is MatterEvent.DraftSaved -> copy(drafts = drafts.filter { it.id != event.draft.id } + event.draft)
            // 只是去打听的（不用等结果），不算已经应对了对方的回复。
            is MatterEvent.ActionTaken ->
                copy(actions = actions + event, repliesAnswered = if (event.waitUntil == null) repliesAnswered else replies.size, pursuing = true, snoozedUntil = null)
            is MatterEvent.ReplyReceived -> copy(replies = replies + event.reply)
            is MatterEvent.HandedOff -> this
            is MatterEvent.AdviceReceived -> copy(advice = advice + event)
            is MatterEvent.Snoozed -> copy(snoozedUntil = event.until)
            is MatterEvent.Settled -> copy(outcome = event, snoozedUntil = null)
            is MatterEvent.Reopened -> copy(outcome = null, pursuing = true)
        }.copy(updatedAt = at)

    companion object {
        fun replay(id: String, records: List<LogRecord>): Matter =
            records.fold(Matter(id)) { matter, record -> matter.apply(record.event, record.at) }

        /** 对方这样回，说明他认这笔账。 */
        val ACKNOWLEDGING = setOf(SpeechAct.PROMISE, SpeechAct.ADMIT, SpeechAct.PARTIAL, SpeechAct.AGREE)
    }
}
