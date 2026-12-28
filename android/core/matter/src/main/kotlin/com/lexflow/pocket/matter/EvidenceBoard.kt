package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.Element
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.EvidenceSlot
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.knowledge.Strength
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.model.Verdict

data class SlotStatus(val slot: EvidenceSlot, val evidence: List<Evidence>, val strength: Strength = slot.strength) {
    val filled: Boolean get() = evidence.isNotEmpty()
}

data class ElementStatus(val element: Element, val slots: List<SlotStatus>) {
    /** 几份材料互相印证时逐步接近 1，但一份弱材料顶不上一份强材料。 */
    val coverage: Double get() = 1 - slots.filter { it.filled }.fold(1.0) { left, status -> left * (1 - status.strength.share) }

    /** 只有一份力度一般的，不算够；除非这件事本来就只要这么多，没有别的可补。 */
    val proven: Boolean get() = coverage >= ENOUGH || slots.all { it.filled && it.strength != Strength.WEAK }

    companion object {
        const val ENOUGH = 0.7
    }
}

/** 还缺的一格材料，以及为什么先补它。 */
data class Gap(val element: Element, val slot: EvidenceSlot, val because: String)

/** 证据拼图：每个要证明的事实有哪些材料、还缺什么。 */
data class EvidenceBoard(val elements: List<ElementStatus>) {
    /** 按重要程度加权的齐全程度，0 到 1。只帮助判断先补什么，不代表能不能赢。 */
    val ready: Double
        get() {
            val total = elements.sumOf { it.element.weight }
            return if (total == 0) 1.0 else elements.sumOf { it.element.weight * it.coverage } / total
        }

    val missing: Set<String> get() = elements.filter { !it.proven }.map { it.element.id }.toSet()

    /** 缺口按「会不会消失、重不重要、管不管用」排序。鉴别结果不是能去补的材料，不列。 */
    val gaps: List<Gap>
        get() =
            elements
                .filter { !it.proven }
                .flatMap { status -> status.slots.filter { !it.filled && EvidenceKind.FINDING !in it.slot.kinds }.map { status to it.slot } }
                .sortedWith(
                    compareByDescending<Pair<ElementStatus, EvidenceSlot>> { (status, slot) -> slot.perishable != null && status.element.weight >= 2 }
                        .thenByDescending { (status, slot) -> status.element.weight * (1 - status.coverage) * slot.strength.share },
                ).map { (status, slot) -> Gap(status.element, slot, slot.perishable ?: "用来说明「${status.element.title}」") }

    companion object {
        fun of(playbook: Playbook, matter: Matter): EvidenceBoard =
            EvidenceBoard(playbook.elements.map { element -> ElementStatus(element, element.evidence.map { status(element, it, matter) }) })

        private fun status(element: Element, slot: EvidenceSlot, matter: Matter): SlotStatus {
            if (EvidenceKind.FINDING in slot.kinds) return finding(slot, matter)
            val placed = matter.placements.filter { it.element == element.id && it.slot == slot.id }.map { it.evidence }
            return SlotStatus(slot, matter.evidence.filter { it.id in placed })
        }

        /** 写明是 AI 的照剧本定的力度算；只有模型线索的，无论剧本怎么写都算较弱；别的结论证明不了什么，不放。 */
        private fun finding(slot: EvidenceSlot, matter: Matter): SlotStatus {
            val declared = matter.findings.filter { it.verdict == Verdict.DECLARED }.map { it.evidence }
            val clues = matter.findings.filter { it.verdict == Verdict.CLUES }.map { it.evidence }
            return if (declared.isNotEmpty()) SlotStatus(slot, declared) else SlotStatus(slot, clues, Strength.WEAK)
        }
    }
}

/** 一份新材料可能属于哪一格。[because] 说明是怎么看出来的，[sure] 表示材料里有好几处这样的字，不只是意思接近。 */
data class PlacementGuess(val element: Element, val slot: EvidenceSlot, val score: Double, val because: String, val sure: Boolean)

/** 按材料里的文字猜它能说明什么。先替用户放好，放错了可以改。 */
class EvidenceSorter(private val likeness: Likeness) {
    fun guess(playbook: Playbook, kind: EvidenceKind, text: String): List<PlacementGuess> {
        val lines = text.lines().filter { it.length >= SHORTEST_LINE }
        return playbook.elements
            .flatMap { element -> element.evidence.map { element to it } }
            .filter { (_, slot) -> kind in slot.kinds }
            .mapNotNull { (element, slot) -> judge(element, slot, text, lines) }
            .sortedByDescending { it.score }
            .distinctBy { it.element.id }
    }

    private fun judge(element: Element, slot: EvidenceSlot, text: String, lines: List<String>): PlacementGuess? {
        val matched = slot.hints.filter { it in text }
        val closest = lines.maxOfOrNull { likeness.between(it, slot.title) } ?: 0f
        val value = (element.weight + slot.strength.share) / MOST_VALUE
        return when {
            matched.isNotEmpty() -> PlacementGuess(element, slot, matched.size + closest + value, "里面提到「${matched.take(3).joinToString("」「")}」", sure = matched.size >= SURE)
            closest >= CLOSE -> PlacementGuess(element, slot, closest + value, "内容和「${slot.title}」接近", sure = false)
            else -> null
        }
    }

    private companion object {
        const val SHORTEST_LINE = 4
        const val CLOSE = 0.65f
        const val SURE = 2
        const val MOST_VALUE = 10.0
    }
}
