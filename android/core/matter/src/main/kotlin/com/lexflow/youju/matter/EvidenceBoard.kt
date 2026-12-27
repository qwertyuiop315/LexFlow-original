package com.lexflow.youju.matter

import com.lexflow.youju.knowledge.Element
import com.lexflow.youju.knowledge.EvidenceKind
import com.lexflow.youju.knowledge.EvidenceSlot
import com.lexflow.youju.knowledge.Playbook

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

/** 一份新材料可能属于哪一格。[matched] 是看出来的依据。 */
data class PlacementGuess(val element: Element, val slot: EvidenceSlot, val matched: List<String>)

/** 按材料里的文字猜它能说明什么。只给建议，放不放由用户点。 */
object EvidenceSorter {
    fun guess(playbook: Playbook, kind: EvidenceKind, text: String, limit: Int = 3): List<PlacementGuess> =
        playbook.elements
            .flatMap { element -> element.evidence.map { element to it } }
            .filter { (_, slot) -> kind in slot.kinds }
            .map { (element, slot) -> PlacementGuess(element, slot, slot.hints.filter { it in text }) }
            .filter { it.matched.isNotEmpty() }
            .sortedByDescending { it.matched.size * 10 + it.element.weight + it.slot.strength.share }
            .distinctBy { it.element.id }
            .take(limit)
}
