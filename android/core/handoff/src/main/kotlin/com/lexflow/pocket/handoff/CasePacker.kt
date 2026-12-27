package com.lexflow.pocket.handoff

import com.lexflow.pocket.knowledge.FactKind
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.privacy.AliasBook
import com.lexflow.pocket.privacy.SensitiveKind
import java.time.LocalDate

/** 用户在移交前选好要带上什么。默认不带材料里的文字，也不带原文件。 */
data class PackingChoice(
    val evidenceText: Boolean = false,
    val drafts: Boolean = true,
    /** 要带原文件的材料编号，和它们的类型、大小。 */
    val attachments: Map<String, Attachment> = emptyMap(),
    val ask: String,
)

/**
 * 把一件事整理成交给工作台的材料。
 *
 * 所有文字都先过一遍脱敏：称呼、号码、地址换成占位符，对照表留在 [aliases] 里不出手机。
 * [known] 是光看写法认不出来的那些，如双方的名字。
 */
class CasePacker(private val aliases: AliasBook, private val known: Map<String, SensitiveKind>) {
    fun pack(assessment: Assessment, choice: PackingChoice): CasePacket {
        val matter = assessment.matter
        return CasePacket(
            schemaVersion = CasePacket.VERSION,
            title = mask(matter.title),
            playbook = matter.playbook,
            playbookTitle = assessment.playbook.title,
            facts = facts(assessment),
            materials = matter.evidence.map { material(it, choice) },
            timeline = timeline(matter, assessment),
            elements =
                assessment.board.elements.map { status ->
                    ElementEntry(
                        title = status.element.title,
                        proven = status.proven,
                        materials = status.slots.flatMap { it.evidence }.map { mask(it.title) }.distinct(),
                        missing = status.slots.filter { !it.filled }.map { it.slot.title },
                    )
                },
            drafts = if (choice.drafts) matter.drafts.map { DraftEntry(it.id, it.title, mask(it.text), it.laws) } else emptyList(),
            questions = assessment.openQuestions.map { it.text },
            ask = mask(choice.ask),
        )
    }

    private fun mask(text: String): String = aliases.mask(text, known)

    private fun material(evidence: Evidence, choice: PackingChoice) =
        MaterialEntry(
            id = evidence.id,
            title = mask(evidence.title),
            media = evidence.inspection?.media,
            arrival = evidence.arrival,
            sha256 = evidence.sha256,
            text = if (choice.evidenceText) evidence.text?.let(::mask) else null,
            inspection = evidence.inspection?.masked(choice.evidenceText),
            attachment = choice.attachments[evidence.id],
        )

    /** 话术原句和听出来的话都是材料里的原文，没选带文字就不带。 */
    private fun Inspection.masked(withText: Boolean): Inspection =
        copy(
            cards = cards.filter { withText || it.id != EvidenceCard.SPOKEN }.map { it.copy(observation = mask(it.observation), details = it.details.map(::mask)) },
            signs = signs.map { it.copy(quote = if (withText) mask(it.quote) else "") },
        )

    private fun facts(assessment: Assessment): List<FactEntry> {
        val matter = assessment.matter
        val other = matter.counterpart?.let { FactEntry("对方", mask(it)) }
        return listOfNotNull(other) +
            assessment.playbook.facts.mapNotNull { fact ->
                val value =
                    when (fact.kind) {
                        FactKind.MONEY -> matter.money(fact.id)?.toString()
                        FactKind.DATE -> matter.day(fact.id)?.let(::readable)
                        FactKind.TEXT, FactKind.LINK -> matter.facts[fact.id]?.let(::mask)
                    }
                value?.let { FactEntry(fact.label, it) }
            } +
            assessment.playbook.questions.mapNotNull { question ->
                question.options.find { it.id == matter.answers[question.id] }?.let { FactEntry(question.text, it.label) }
            }
    }

    private fun timeline(matter: Matter, assessment: Assessment): List<TimelineEntry> {
        val looked = matter.evidence.mapNotNull { item -> item.happenedAt?.let { entry(it.toLocalDate(), ME, "存下「${item.title}」") } }
        val acted = matter.actions.map { entry(it.on, ME, it.title(assessment)) }
        val replied = matter.replies.map { entry(it.receivedOn, THEM, "${it.act.label}：${it.text}") }
        return (looked + acted + replied).sortedBy { it.day }
    }

    private fun entry(day: LocalDate, who: String, text: String) = TimelineEntry(day, who, mask(text))

    private fun MatterEvent.ActionTaken.title(assessment: Assessment): String {
        val option = assessment.playbook.option(option)?.title ?: "办了一步"
        return assessment.matter.drafts.find { it.id == draft }?.let { "$option，通过$via 发出《${it.title}》" } ?: option
    }

    private companion object {
        const val ME = "我"
        const val THEM = "对方"
    }
}

/** 工作台的意见换回真名。认不出的占位符会原样留着，界面上能看出来。 */
fun AdvicePacket.restored(aliases: AliasBook): AdvicePacket =
    copy(
        comment = aliases.restore(comment),
        reviews = reviews.map { it.copy(note = it.note?.let(aliases::restore)) },
        draftEdits = draftEdits.map { it.copy(text = aliases.restore(it.text), reason = aliases.restore(it.reason)) },
        evidenceRequests = evidenceRequests.map(aliases::restore),
    )
