package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.FactKind
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.model.Inspection

/** 鉴别完一份内容后的建议：可能是哪类处境、是不是哪件老事的后续。选哪个由用户定。 */
data class Proposal(val situations: List<Playbook>, val continues: MatterGuess?)

/** 把一份看过的内容接到要办的事上。 */
class Intake(private val pack: KnowledgePack, private val matcher: MatterMatcher, private val sorter: EvidenceSorter) {
    constructor(pack: KnowledgePack, likeness: Likeness) : this(pack, MatterMatcher(likeness), EvidenceSorter(likeness))

    fun propose(evidence: Evidence, chatTitle: String?, matters: List<Matter>): Proposal {
        val text = evidence.text.orEmpty()
        val inspection = evidence.inspection
        val situations = if (inspection == null) pack.playbooks else pack.rank(text, inspection.media, inspection.ploys)
        return Proposal(situations, matcher.guess(evidence.sha256, chatTitle, text, matters))
    }

    /** 用户选了处境。已有的材料先按内容放进拼图，放错了可以改。 */
    fun pursue(matter: Matter, playbook: Playbook): List<MatterEvent> =
        listOf(MatterEvent.SituationChosen(playbook.id, playbook.subject)) + matter.evidence.flatMap { place(it, playbook) } + listOfNotNull(link(matter, playbook))

    /** 接着一件在办的事补材料。[into] 是用户点着哪一格存的，写成「要件 to 格子」；没点着就按内容猜。 */
    fun attach(matter: Matter, evidence: List<Evidence>, reply: Reply? = null, into: Pair<String, String>? = null): List<MatterEvent> {
        val playbook = matter.playbook?.let(pack::playbook)
        val placed = evidence.flatMap { item -> if (into != null) listOf(MatterEvent.EvidencePlaced(item.id, into.first, into.second)) else playbook?.let { place(item, it) }.orEmpty() }
        return evidence.map(MatterEvent::EvidenceAdded) + placed +
            listOfNotNull(reply?.let { MatterEvent.ReplyReceived(it.copy(evidence = it.evidence ?: evidence.firstOrNull()?.id)) })
    }

    /** 分享来的文字里带着网址的，替用户填到「链接」那一项。 */
    private fun link(matter: Matter, playbook: Playbook): MatterEvent? {
        val fact = playbook.facts.firstOrNull { it.kind == FactKind.LINK && it.id !in matter.facts } ?: return null
        val found = matter.evidence.firstNotNullOfOrNull { item -> item.text?.let(LINK::find)?.value } ?: return null
        return MatterEvent.FactNoted(fact.id, found)
    }

    /** 一张聊天截图常常既看得出对方冒充谁，又有要钱的原话，所以拿得准的几格都放；都拿不准时，放最像的一格。 */
    private fun place(evidence: Evidence, playbook: Playbook): List<MatterEvent> {
        val guesses = sorter.guess(playbook, evidence.kind, evidence.text.orEmpty())
        return guesses.filterIndexed { index, guess -> index == 0 || guess.sure }.map { MatterEvent.EvidencePlaced(evidence.id, it.element.id, it.slot.id) }
    }

    companion object {
        private val LINK = Regex("""https?://[^\s\u3000-\u9fff\uff00-\uffef]+""")

        /** 先只记下看过，不立事。 */
        fun look(title: String, evidence: List<Evidence>, counterpart: String? = null): List<MatterEvent> =
            listOf(MatterEvent.Opened(title, counterpart = counterpart)) + evidence.map(MatterEvent::EvidenceAdded)

        /** 列表里显示的名字：有字用开头几个字，没有就说从哪来的什么。 */
        fun title(inspection: Inspection, origin: String, text: String?): String =
            text?.lineSequence()?.map(String::trim)?.firstOrNull { it.length >= SHORTEST_TITLE }?.let { if (it.length > LONGEST_TITLE) it.take(LONGEST_TITLE) + "…" else it }
                ?: "${origin}里的${inspection.media.label}"

        private const val SHORTEST_TITLE = 4
        private const val LONGEST_TITLE = 16
    }
}
