package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.Element
import com.lexflow.zuoshu.knowledge.EvidenceKind
import com.lexflow.zuoshu.knowledge.EvidenceSlot
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.language.Likeness

data class SlotStatus(val slot: EvidenceSlot, val evidence: List<Evidence>) {
    val filled: Boolean get() = evidence.isNotEmpty()
}

data class ElementStatus(val element: Element, val slots: List<SlotStatus>) {
    /** 几份材料互相印证时逐步接近 1，但一份弱材料顶不上一份强材料。 */
    val coverage: Double get() = 1 - slots.filter { it.filled }.fold(1.0) { left, status -> left * (1 - status.slot.strength.share) }
    val proven: Boolean get() = coverage >= ENOUGH

    companion object {
        const val ENOUGH = 0.6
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

    /** 缺口按「会不会消失、重不重要、管不管用」排序。 */
    val gaps: List<Gap>
        get() =
            elements
                .filter { !it.proven }
                .flatMap { status -> status.slots.filter { !it.filled }.map { status to it.slot } }
                .sortedWith(
                    compareByDescending<Pair<ElementStatus, EvidenceSlot>> { (status, slot) -> slot.perishable != null && status.element.weight >= 2 }
                        .thenByDescending { (status, slot) -> status.element.weight * (1 - status.coverage) * slot.strength.share },
                ).map { (status, slot) -> Gap(status.element, slot, slot.perishable ?: "用来说明「${status.element.title}」") }

    companion object {
        fun of(playbook: Playbook, matter: Matter): EvidenceBoard {
            val byId = matter.evidence.associateBy { it.id }
            return EvidenceBoard(
                playbook.elements.map { element ->
                    ElementStatus(
                        element,
                        element.evidence.map { slot ->
                            val placed = matter.placements.filter { it.element == element.id && it.slot == slot.id }
                            SlotStatus(slot, placed.mapNotNull { byId[it.evidence] })
                        },
                    )
                },
            )
        }
    }
}

/** 一份新材料可能属于哪一格。[because] 说明是怎么看出来的。 */
data class PlacementGuess(val element: Element, val slot: EvidenceSlot, val score: Double, val because: String)

/** 按材料里的文字猜它能说明什么。只给建议，放不放由用户点。 */
class EvidenceSorter(private val likeness: Likeness) {
    /** [promised] 表示材料里有对方答应的话，这时先放进「当时怎么说的」那一格，不按提到的词猜。 */
    fun guess(playbook: Playbook, kind: EvidenceKind, text: String, promised: Boolean = false, limit: Int = 3): List<PlacementGuess> {
        val lines = text.lines().filter { it.length >= SHORTEST_LINE }
        return playbook.elements
            .flatMap { element -> element.evidence.map { element to it } }
            .filter { (_, slot) -> kind in slot.kinds }
            .mapNotNull { (element, slot) -> if (promised && slot.holdsPromise) PlacementGuess(element, slot, CERTAIN, "里面有对方答应的话") else judge(element, slot, text, lines) }
            .sortedByDescending { it.score }
            .distinctBy { it.element.id }
            .take(limit)
    }

    private fun judge(element: Element, slot: EvidenceSlot, text: String, lines: List<String>): PlacementGuess? {
        val matched = slot.hints.filter { it in text }
        val closest = lines.maxOfOrNull { likeness.between(it, slot.title) } ?: 0f
        val value = (element.weight + slot.strength.share) / MOST_VALUE
        return when {
            matched.isNotEmpty() -> PlacementGuess(element, slot, matched.size + closest + value, "里面提到「${matched.take(3).joinToString("」「")}」")
            closest >= CLOSE -> PlacementGuess(element, slot, closest + value, "内容和「${slot.title}」接近")
            else -> null
        }
    }

    private companion object {
        const val SHORTEST_LINE = 4
        const val CLOSE = 0.65f
        const val MOST_VALUE = 10.0
        const val CERTAIN = 100.0
    }
}
