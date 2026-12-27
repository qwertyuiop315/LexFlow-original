package com.lexflow.zuoshu.capture

import com.lexflow.zuoshu.knowledge.EvidenceSlot
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.language.AmountParser
import com.lexflow.zuoshu.matter.Confirmed
import com.lexflow.zuoshu.matter.Evidence
import com.lexflow.zuoshu.matter.Intake
import com.lexflow.zuoshu.matter.Promise
import com.lexflow.zuoshu.matter.Reply
import com.lexflow.zuoshu.model.Certainty
import com.lexflow.zuoshu.model.Day
import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.model.SpeechAct
import java.math.BigDecimal
import java.util.UUID

/** 留底页上用户能改的全部内容。识别结果只是预填，以用户改过的为准。 */
data class CaptureForm(
    val matter: String? = null,
    val counterpart: String = "",
    val title: String = "",
    val playbook: Playbook,
    val promise: Promise? = null,
    val amountText: String = "",
    val act: SpeechAct? = null,
    /** 同意放进拼图的格子，「要件/格子」。 */
    val placed: Set<Pair<String, String>> = emptySet(),
) {
    val follows: Boolean get() = matter != null

    /** 填的金额看不懂时为真，界面上提示改。 */
    val amountUnclear: Boolean get() = amountText.isNotBlank() && amount == null

    private val amount: Money?
        get() = amountText.trim().toBigDecimalOrNull()?.takeIf { it.isMoney }?.let(Money::yuan) ?: AmountParser.parse(amountText).singleOrNull()?.money

    /** 用户同意放进去的第一格。 */
    val slot: EvidenceSlot? get() = placed.firstOrNull()?.let { (element, slot) -> playbook.element(element)?.evidence?.find { it.id == slot } }

    val complete: Boolean get() = counterpart.isNotBlank() && title.isNotBlank() && !amountUnclear && (follows || promise?.what?.isNotBlank() != false)

    fun choose(promise: Promise?): CaptureForm = copy(promise = promise, amountText = promise?.amount?.toString()?.removeSuffix(" 元").orEmpty())

    /** 用户自己定的日子，不再标「大约」。 */
    fun dueOn(day: Day?): CaptureForm = copy(promise = promise?.copy(due = day, certainty = Certainty.EXACT))

    fun confirmed(captured: Captured?, evidence: List<Evidence>, today: Day): Confirmed =
        Confirmed(
            counterpart = counterpart.trim(),
            title = title.trim(),
            playbook = playbook.id,
            promise = promise?.copy(amount = amount, what = promise.what.trim()),
            reply = act?.let { Reply(UUID.randomUUID().toString(), captured?.proposal?.reply?.text.orEmpty(), it, captured?.capturedAt?.toLocalDate() ?: today) },
            evidence = evidence,
            placements = placed.toList(),
        )

    companion object {
        private val BigDecimal.isMoney: Boolean get() = signum() > 0 && stripTrailingZeros().scale() <= 2 && precision() - scale() <= 10

        /** 用识别结果预填。旧事的后续只记回复；对方给了新日子才换掉原来的承诺。 */
        fun from(captured: Captured): CaptureForm {
            val proposal = captured.proposal
            val follows = proposal.continues != null
            val first = proposal.promises.firstOrNull { !follows || it.by == Speaker.OTHER && it.due != null && !it.partial }
            return CaptureForm(
                matter = proposal.continues?.matter?.id,
                counterpart = proposal.counterpart,
                title = proposal.title,
                playbook = proposal.playbook,
                act = proposal.reply?.act,
                placed = captured.placements.take(1).map { it.element.id to it.slot.id }.toSet(),
            ).choose(first?.let { Intake.promise(it, proposal.transcript) })
        }

        /** 什么都没认出来，或者用户想自己写。 */
        fun blank(playbook: Playbook, counterpart: String = ""): CaptureForm =
            CaptureForm(
                counterpart = counterpart,
                title = playbook.subject,
                playbook = playbook,
                promise = Promise(UUID.randomUUID().toString(), Speaker.OTHER, ""),
            )
    }
}
