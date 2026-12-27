package com.lexflow.zuoshu.desk

import com.lexflow.zuoshu.knowledge.KnowledgePack
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.matter.LogRecord
import com.lexflow.zuoshu.matter.MatterEvent
import com.lexflow.zuoshu.matter.readable
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.model.Timestamp

enum class TimelineKind { THEM, ME, NOTE }

/** 「经过」里的一行。[quote] 是对方原话。 */
data class TimelineItem(val at: Timestamp, val kind: TimelineKind, val title: String, val quote: String? = null)

/** 把记录写成用户看得懂的经过。内部步骤（归类材料、回答问题）不单独列出。 */
class Timeline(private val pack: KnowledgePack, private val playbook: Playbook, private val counterpart: String) {
    fun of(history: List<LogRecord>): List<TimelineItem> = history.mapNotNull { record -> describe(record.event, record.at) }.reversed()

    private fun describe(event: MatterEvent, at: Timestamp): TimelineItem? {
        fun them(title: String, quote: String? = null) = TimelineItem(at, TimelineKind.THEM, title, quote)

        fun me(title: String) = TimelineItem(at, TimelineKind.ME, title)

        fun note(title: String, quote: String? = null) = TimelineItem(at, TimelineKind.NOTE, title, quote)
        return when (event) {
            is MatterEvent.Opened -> note("留了底")
            is MatterEvent.PromiseRecorded -> {
                val promise = event.promise
                val details = listOfNotNull(promise.what, promise.amount?.toString(), promise.due?.let { "${readable(it)}之前" }).joinToString("，")
                if (promise.by == Speaker.OTHER) them("${counterpart}答应：$details", promise.quote) else me("你答应：$details")
            }
            is MatterEvent.PromiseCorrected -> note("改了承诺的内容")
            is MatterEvent.PaymentReceived -> them("收到 ${event.amount}")
            is MatterEvent.EvidenceAdded -> note("存了材料：${event.evidence.title}")
            is MatterEvent.EvidenceRemoved -> note("删了一份材料")
            is MatterEvent.PlaybookChanged -> note("改成「${pack.playbook(event.playbook)?.subject ?: "其他"}」类的事")
            is MatterEvent.PursuitStarted -> me("开始处理")
            is MatterEvent.ActionTaken -> me("${playbook.option(event.option)?.title ?: "联系了对方"}（${event.via}）")
            is MatterEvent.ReplyReceived -> them("${counterpart}回复：${event.reply.act.label}", event.reply.text)
            is MatterEvent.HandedOff -> me("脱敏后交给${event.to}")
            is MatterEvent.AdviceReceived -> note("${event.from}的意见", event.text)
            is MatterEvent.Settled -> note(event.outcome.label, event.note)
            is MatterEvent.Reopened -> note("重新打开")
            is MatterEvent.EvidencePlaced, is MatterEvent.SlotSkipped, is MatterEvent.QuestionAnswered, is MatterEvent.DateNoted,
            is MatterEvent.PlaceNoted, is MatterEvent.DraftSaved, is MatterEvent.Snoozed,
            -> null
        }
    }
}
