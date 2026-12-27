package com.lexflow.pocket.handoff

import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.privacy.AliasBook
import java.time.LocalDate

/** 用户在移交前选好要带上什么。默认不带材料里的文字。 */
data class PackingChoice(val evidenceText: Boolean = false, val drafts: Boolean = true, val ask: String)

/**
 * 把一件事整理成交给帮手的材料。
 *
 * 所有文字都先过一遍脱敏：称呼、号码、地址换成占位符，对照表留在 [aliases] 里不出手机。
 */
class CasePacker(private val aliases: AliasBook, private val names: Collection<String>) {
    fun pack(assessment: Assessment, choice: PackingChoice): CasePacket {
        val matter = assessment.matter
        return CasePacket(
            title = mask(matter.title),
            playbook = assessment.playbook.id,
            playbookTitle = assessment.playbook.title,
            summary = mask(summary(matter)),
            amount = matter.outstanding?.toString(),
            dueDate = matter.due,
            timeline = timeline(matter),
            elements =
                assessment.board.elements.map { status ->
                    ElementEntry(
                        title = status.element.title,
                        proven = status.proven,
                        materials = status.slots.flatMap { it.evidence }.map { mask(it.title) }.distinct(),
                        missing = status.slots.filter { !it.filled }.map { it.slot.title },
                    )
                },
            evidence =
                matter.evidence.map { EvidenceEntry(it.id, mask(it.title), it.kind.label, it.sha256, if (choice.evidenceText) it.text?.let(::mask) else null) },
            drafts = if (choice.drafts) matter.drafts.map { DraftEntry(it.id, it.title, mask(it.text), it.laws) } else emptyList(),
            questions = assessment.openQuestions.map { it.text },
            ask = mask(choice.ask),
        )
    }

    private fun mask(text: String): String = aliases.mask(text, names)

    private fun summary(matter: Matter): String {
        val promise = matter.promise ?: return matter.title
        val date = promise.saidAt?.toLocalDate()?.let { "${readable(it)}，" }.orEmpty()
        val due = promise.due?.let { "，约定 ${readable(it)}之前" }.orEmpty()
        val quote = promise.quote?.let { "原话：「$it」" } ?: "没有留下原话。"
        return "$date${matter.counterpart}答应${promise.what}${matter.amount?.let { " $it" }.orEmpty()}$due。$quote"
    }

    private fun timeline(matter: Matter): List<TimelineEntry> {
        val said = matter.promises.mapNotNull { promise -> entry(promise.saidAt?.toLocalDate(), if (promise.by == Speaker.ME) ME else THEM, promise.quote ?: promise.what) }
        val acted = matter.actions.mapNotNull { action -> entry(action.on, ME, action.title(matter)) }
        val replied = matter.replies.mapNotNull { reply -> entry(reply.receivedOn, THEM, "${reply.act.label}：${reply.text}") }
        val paid = matter.payments.mapNotNull { payment -> entry(payment.on, THEM, "给了 ${payment.amount}") }
        return (said + acted + replied + paid).sortedBy { it.day }
    }

    private fun entry(day: LocalDate?, who: String, text: String): TimelineEntry? = day?.let { TimelineEntry(it, who, mask(text)) }

    private fun MatterEvent.ActionTaken.title(matter: Matter): String =
        matter.drafts.find { it.id == draft }?.let { "通过$via 发出《${it.title}》" } ?: "通过$via 联系了对方"

    private companion object {
        const val ME = "我"
        const val THEM = "对方"
    }
}

/** 帮手的意见换回真名。认不出的占位符会原样留着，界面上能看出来。 */
fun AdvicePacket.restored(aliases: AliasBook): AdvicePacket =
    copy(
        comment = aliases.restore(comment),
        draftEdits = draftEdits.map { it.copy(text = aliases.restore(it.text), reason = aliases.restore(it.reason)) },
        evidenceRequests = evidenceRequests.map(aliases::restore),
    )
