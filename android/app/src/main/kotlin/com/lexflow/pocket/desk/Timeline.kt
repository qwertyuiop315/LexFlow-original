package com.lexflow.pocket.desk

import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.matter.LogRecord
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.model.Speaker.ME
import com.lexflow.pocket.model.Timestamp

enum class TimelineKind { THEM, ME, NOTE }

/** 「经过」里的一行。[quote] 是对方原话或意见原文。 */
data class TimelineItem(val at: Timestamp, val kind: TimelineKind, val title: String, val quote: String? = null)

/** 把记录写成用户看得懂的经过。内部步骤（归类材料、回答问题）不单独列出。 */
class Timeline(private val pack: KnowledgePack, private val playbook: Playbook, private val other: String) {
    fun of(history: List<LogRecord>): List<TimelineItem> = history.mapNotNull { record -> describe(record.event, record.at) }.reversed()

    private fun describe(event: MatterEvent, at: Timestamp): TimelineItem? {
        fun them(title: String, quote: String? = null) = TimelineItem(at, TimelineKind.THEM, title, quote)
        fun me(title: String) = TimelineItem(at, TimelineKind.ME, title)
        fun note(title: String, quote: String? = null) = TimelineItem(at, TimelineKind.NOTE, title, quote)
        return when (event) {
            is MatterEvent.EvidenceAdded -> {
                val verdict = event.evidence.inspection?.verdict?.let { "，手机初查：${it.label}" }.orEmpty()
                note("存下「${event.evidence.title}」$verdict")
            }
            is MatterEvent.Inspected -> note("重新看了一遍：${event.inspection.verdict.label}")
            is MatterEvent.EvidenceRemoved -> note("删了一份材料")
            is MatterEvent.SituationChosen -> me("开始办：${pack.playbook(event.playbook)?.title ?: event.title}")
            is MatterEvent.ActionTaken -> me("${playbook.option(event.option)?.title ?: "联系了对方"}（${event.via}）")
            is MatterEvent.ReplyReceived -> them("${other}回话：${event.reply.act.label}", event.reply.text)
            is MatterEvent.HandedOff -> me("脱敏加密后交给${event.to}")
            is MatterEvent.AdviceReceived -> note("${event.from}送回了${if (event.reviews.isEmpty()) "意见" else "复核结果和意见"}", event.text)
            is MatterEvent.Settled -> note(event.outcome.label, event.note)
            is MatterEvent.Reopened -> note("重新打开")
            is MatterEvent.Opened, is MatterEvent.EvidencePlaced, is MatterEvent.EvidenceTakenOut, is MatterEvent.SlotSkipped, is MatterEvent.QuestionAnswered, is MatterEvent.FactNoted,
            is MatterEvent.CounterpartNamed, is MatterEvent.CardsAdopted, is MatterEvent.DraftSaved, is MatterEvent.Snoozed,
            -> null
        }
    }
}
