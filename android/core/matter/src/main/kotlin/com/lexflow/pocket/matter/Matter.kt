package com.lexflow.pocket.matter

import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Timestamp
import com.lexflow.pocket.model.Verdict

/** 事情走到哪一步了。 */
enum class Phase(val label: String) {
    LOOKED("看过"),
    WORKING("在办"),
    CLOSED("了结"),
}

data class Placement(val evidence: String, val element: String, val slot: String)

/** 一份材料目前的鉴别结果。工作台复核过的，以复核为准。 */
data class Finding(val evidence: Evidence, val verdict: Verdict, val cards: List<EvidenceCard>, val review: Review?)

/** 一件事现在的样子，全部由记录推出来，本身不存盘。 */
data class Matter(
    val id: String,
    val title: String = "",
    val counterpart: String? = null,
    /** 选了处境才有；为空说明只是看看。 */
    val playbook: String? = null,
    val openedAt: Timestamp? = null,
    val updatedAt: Timestamp? = null,
    val evidence: List<Evidence> = emptyList(),
    val placements: Set<Placement> = emptySet(),
    /** 用户对每份材料采纳了哪些证据卡。没定过的按默认。 */
    val adopted: Map<String, Set<String>> = emptyMap(),
    /** 用户说拿不到的材料，按「要件/格子」记。 */
    val skipped: Set<Pair<String, String>> = emptySet(),
    val answers: Map<String, String> = emptyMap(),
    val facts: Map<String, String> = emptyMap(),
    val drafts: List<Draft> = emptyList(),
    val actions: List<MatterEvent.ActionTaken> = emptyList(),
    val replies: List<Reply> = emptyList(),
    /** 上一次行动时已经看过几条回复；多出来的就是还没应对的。 */
    val repliesAnswered: Int = 0,
    /** 最近一次直接找对方是哪天。对方回过话就清掉。 */
    val askedOn: Day? = null,
    val advice: List<MatterEvent.AdviceReceived> = emptyList(),
    val snoozedUntil: Day? = null,
    val outcome: MatterEvent.Settled? = null,
) {
    val phase: Phase
        get() =
            when {
                outcome != null -> Phase.CLOSED
                playbook == null -> Phase.LOOKED
                else -> Phase.WORKING
            }

    /** 每份鉴别过的材料现在的结果。 */
    val findings: List<Finding>
        get() {
            val reviews = advice.flatMap { it.reviews }
            return evidence.mapNotNull { item ->
                val inspection = item.inspection ?: return@mapNotNull null
                val review = reviews.lastOrNull { it.material == item.id && it.sha256 == item.sha256 }
                Finding(item, review?.verdict ?: inspection.verdict, review?.cards ?: inspection.cards, review)
            }
        }

    /** 几份材料里依据最硬的那个结果，代表整件事。 */
    val finding: Finding? get() = findings.minByOrNull { it.verdict }

    /** 写进文书的证据卡。没定过时只采纳能当场核对的，模型估计要用户自己勾。 */
    fun adoptedCards(finding: Finding): List<EvidenceCard> {
        val chosen = adopted[finding.evidence.id]
        return finding.cards.filter { if (chosen == null) it.basis.checkable && finding.verdict == Verdict.DECLARED else it.id in chosen }
    }

    fun money(fact: String): Money? = facts[fact]?.toBigDecimalOrNull()?.let(Money::yuan)

    fun day(fact: String): Day? = facts[fact]?.let { runCatching { Day.parse(it) }.getOrNull() }

    val unansweredReply: Reply? get() = replies.lastOrNull().takeIf { replies.size > repliesAnswered }
    val lastReply: Reply? get() = replies.lastOrNull()

    /** 最近办的、要等结果的那一步。只是去打听的不算。 */
    val pending: MatterEvent.ActionTaken? get() = actions.lastOrNull { it.waitUntil != null }

    fun apply(event: MatterEvent, at: Timestamp): Matter =
        when (event) {
            is MatterEvent.Opened -> copy(title = event.title, playbook = event.playbook, counterpart = event.counterpart, openedAt = at)
            // 换了处境，要证明的事和问题都不一样了；材料、事实和鉴别结果留着。
            is MatterEvent.SituationChosen ->
                copy(playbook = event.playbook, title = event.title, placements = emptySet(), skipped = emptySet(), answers = emptyMap())
            is MatterEvent.EvidenceAdded -> copy(evidence = evidence.filter { it.id != event.evidence.id } + event.evidence)
            is MatterEvent.Inspected -> copy(evidence = evidence.map { if (it.id == event.evidence) it.copy(inspection = event.inspection) else it }, adopted = adopted - event.evidence)
            is MatterEvent.EvidencePlaced -> copy(placements = placements + Placement(event.evidence, event.element, event.slot))
            is MatterEvent.EvidenceTakenOut -> copy(placements = placements - Placement(event.evidence, event.element, event.slot))
            is MatterEvent.EvidenceRemoved ->
                copy(evidence = evidence.filter { it.id != event.evidence }, placements = placements.filter { it.evidence != event.evidence }.toSet(), adopted = adopted - event.evidence)
            is MatterEvent.CardsAdopted -> copy(adopted = adopted + (event.evidence to event.cards))
            is MatterEvent.SlotSkipped -> copy(skipped = skipped + (event.element to event.slot))
            is MatterEvent.QuestionAnswered -> copy(answers = answers + (event.question to event.choice))
            is MatterEvent.FactNoted -> copy(facts = facts + (event.fact to event.value))
            is MatterEvent.CounterpartNamed -> copy(counterpart = event.name)
            is MatterEvent.DraftSaved -> copy(drafts = drafts.filter { it.id != event.draft.id } + event.draft)
            // 只是去打听的（不用等结果），不算已经应对了对方的回复。
            is MatterEvent.ActionTaken ->
                copy(
                    actions = actions + event,
                    repliesAnswered = if (event.waitUntil == null) repliesAnswered else replies.size,
                    askedOn = if (event.direct) event.on else askedOn,
                    snoozedUntil = null,
                )
            is MatterEvent.ReplyReceived -> copy(replies = replies + event.reply, askedOn = null)
            is MatterEvent.HandedOff -> this
            // 复核换了卡片，原来勾的作废，重新按默认来。
            is MatterEvent.AdviceReceived -> copy(advice = advice + event, adopted = adopted - event.reviews.map { it.material }.toSet())
            is MatterEvent.Snoozed -> copy(snoozedUntil = event.until)
            is MatterEvent.Settled -> copy(outcome = event, snoozedUntil = null)
            is MatterEvent.Reopened -> copy(outcome = null)
        }.copy(updatedAt = at)

    companion object {
        fun replay(id: String, records: List<LogRecord>): Matter =
            records.fold(Matter(id)) { matter, record -> matter.apply(record.event, record.at) }
    }
}
