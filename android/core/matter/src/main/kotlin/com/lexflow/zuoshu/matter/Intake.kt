package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.KnowledgePack
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.language.Likeness
import com.lexflow.zuoshu.language.ReadMessage
import com.lexflow.zuoshu.language.Reading
import com.lexflow.zuoshu.language.TextSimilarity
import com.lexflow.zuoshu.model.Certainty
import com.lexflow.zuoshu.model.PromiseCandidate
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.model.SpeechAct
import com.lexflow.zuoshu.model.Transcript
import java.util.UUID

/** 对方这次说了什么、是什么意思。[reasons] 说明判断依据，用户可以改。 */
data class ReplyCandidate(val text: String, val act: SpeechAct, val reasons: List<String>)

/** 读完一段聊天后的建议：对方是谁、答应了什么、是新事还是旧事的后续。全部等用户确认。 */
data class Proposal(
    val transcript: Transcript,
    val counterpart: String,
    val title: String,
    val playbook: Playbook,
    /** 对方答应的排前面，自己答应对方的排后面。 */
    val promises: List<PromiseCandidate>,
    val continues: MatterGuess?,
    val reply: ReplyCandidate?,
    /** 对方说已经给了，提醒用户去核对到账。 */
    val saysDone: String?,
)

/** 用户在留底页上确认过的内容。 */
data class Confirmed(
    val counterpart: String,
    val title: String,
    val playbook: String,
    val promise: Promise? = null,
    val reply: Reply? = null,
    val evidence: List<Evidence> = emptyList(),
    /** 用户同意放进拼图的位置，适用于这次的全部材料。 */
    val placements: List<Pair<String, String>> = emptyList(),
)

/** 把一段聊天变成可以记下来的事。 */
class Intake(private val pack: KnowledgePack, private val matcher: MatterMatcher) {
    constructor(pack: KnowledgePack, likeness: Likeness) : this(pack, MatterMatcher(likeness))

    fun propose(reading: Reading, transcript: Transcript, matters: List<Matter>): Proposal =
        proposeFor(reading, transcript, matcher.guess(transcript.title, spoken(reading).map { it.message.text }, matters))

    /** 已经知道是哪件事的后续时用；[continues] 为空就当成新的一件。 */
    fun proposeFor(reading: Reading, transcript: Transcript, continues: MatterGuess?): Proposal {
        val spoken = spoken(reading)
        val texts = spoken.map { it.message.text }
        val playbook = continues?.let { pack.playbook(it.matter.playbook) } ?: pack.suggestPlaybook(texts.joinToString("\n"))
        val unseen = continues?.let { guess -> spoken.filterNot { guess.matter.remembers(it.message.text) } } ?: spoken
        val fresh = unseen.map { it.index }.toSet()
        val promises =
            reading.promises
                .filter { continues == null || it.messageIndex in fresh }
                .sortedWith(compareBy<PromiseCandidate> { it.by != Speaker.OTHER }.thenByDescending { it.confidence })
        return Proposal(
            transcript = transcript,
            counterpart = continues?.matter?.counterpart ?: transcript.title ?: spoken.firstNotNullOfOrNull { it.message.name }.orEmpty(),
            title = continues?.matter?.title ?: title(playbook, promises.firstOrNull()),
            playbook = playbook,
            promises = promises,
            continues = continues,
            reply = if (continues == null) null else reply(unseen),
            saysDone = reading.settledHints.lastOrNull { it in fresh }?.let { reading.messages[it].message.text },
        )
    }

    private fun spoken(reading: Reading): List<ReadMessage> = reading.messages.filter { it.message.speaker != Speaker.SYSTEM }

    private fun title(playbook: Playbook, promise: PromiseCandidate?): String =
        if (playbook.id == KnowledgePack.GENERAL) promise?.what ?: playbook.subject else playbook.subject

    /** 对方最近连着说的几句合起来算一次回复，意思以其中最明确的那句为准。 */
    private fun reply(unseen: List<ReadMessage>): ReplyCandidate? {
        val recent = unseen.takeLastWhile { it.message.speaker == Speaker.OTHER }.ifEmpty { unseen.filter { it.message.speaker == Speaker.OTHER } }.takeLast(LONGEST_REPLY)
        val clearest = recent.filter { it.judgement.act !in VAGUE }.maxByOrNull { it.judgement.confidence } ?: recent.lastOrNull() ?: return null
        return ReplyCandidate(recent.joinToString("\n") { it.message.text }, clearest.judgement.act, clearest.judgement.reasons)
    }

    /** 存过的材料、回复和承诺原话里已经有的，就不是新说的。 */
    private fun Matter.remembers(text: String): Boolean {
        val wanted = TextSimilarity.normalized(text)
        return (evidence.mapNotNull { it.text } + replies.map { it.text } + promises.mapNotNull { it.quote }).any { wanted in TextSimilarity.normalized(it) }
    }

    companion object {
        private const val LONGEST_REPLY = 5
        private val VAGUE = setOf(SpeechAct.CHAT, SpeechAct.INFORM)

        /** 新开一件事要写下的记录。 */
        fun open(form: Confirmed): List<MatterEvent> = listOf(MatterEvent.Opened(form.title, form.counterpart, form.playbook)) + follow(form)

        /** 接着一件已有的事往下记。 */
        fun follow(form: Confirmed): List<MatterEvent> {
            val source = form.evidence.firstOrNull()?.id
            return form.evidence.map(MatterEvent::EvidenceAdded) +
                form.evidence.flatMap { item -> form.placements.map { (element, slot) -> MatterEvent.EvidencePlaced(item.id, element, slot) } } +
                listOfNotNull(
                    form.reply?.let { MatterEvent.ReplyReceived(it.copy(evidence = it.evidence ?: source)) },
                    form.promise?.let { MatterEvent.PromiseRecorded(it.copy(evidence = it.evidence ?: source)) },
                )
        }

        /** 把读出的承诺变成可以修改的一条，保留原话和依据。 */
        fun promise(candidate: PromiseCandidate, transcript: Transcript): Promise =
            Promise(
                id = UUID.randomUUID().toString(),
                by = candidate.by,
                what = candidate.what,
                amount = candidate.amount,
                due = candidate.due?.date,
                duePhrase = candidate.due?.phrase,
                certainty = candidate.due?.certainty ?: Certainty.EXACT,
                quote = candidate.quote,
                saidAt = transcript.messages.getOrNull(candidate.messageIndex)?.time,
                condition = candidate.condition,
                partial = candidate.partial,
            )
    }
}
