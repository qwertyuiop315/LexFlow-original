package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.EvidenceKind
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class EvidenceBoardTest {
    private val element = RENT.elements.first()

    private fun with(vararg slots: String): Matter {
        val story = rentStory()
        slots.forEachIndexed { index, slot ->
            story.add(MatterEvent.EvidenceAdded(Evidence("e$index", "材料$index", EvidenceKind.SCREENSHOT, "相册")))
            story.add(MatterEvent.EvidencePlaced("e$index", element.id, slot))
        }
        return story.matter
    }

    @Test
    fun `材料越多越齐，但不会超过一`() {
        val slots = element.evidence.map { it.id }
        val none = EvidenceBoard.of(RENT, with()).ready
        val one = EvidenceBoard.of(RENT, with(slots[0])).ready
        val all = EvidenceBoard.of(RENT, with(*slots.toTypedArray())).ready
        assertEquals(0.0, none, 1e-9)
        assertTrue("$one < $all", one > 0 && all > one && all < 1)
        assertTrue(element.id !in EvidenceBoard.of(RENT, with(slots[0])).missing)
    }

    @Test
    fun `会消失的重要材料排在最前面`() {
        val first = EvidenceBoard.of(RENT, with()).gaps.first()
        assertTrue(first.slot.title, first.slot.perishable != null && first.element.weight >= 2)
        assertEquals(first.slot.perishable, first.because)
    }

    @Test
    fun `按文字猜材料归类，并给出依据`() {
        val slot = element.evidence.first()
        val sorter = EvidenceSorter(LIKENESS)
        val guess = sorter.guess(RENT, slot.kinds.first(), slot.hints.take(3).joinToString("，")).first()
        assertEquals(slot.id, guess.slot.id)
        assertTrue(guess.because, slot.hints.first() in guess.because)
        assertTrue(sorter.guess(RENT, EvidenceKind.SCREENSHOT, "今天天气不错").isEmpty())
    }

    @Test
    fun `对方答应的聊天，先归到当时怎么说的那一格`() {
        val chat = "押金什么时候能退给我呀，麻烦您了\n周五前把2800押金退给你"
        val sorter = EvidenceSorter(LIKENESS)
        assertEquals("ask-chat", sorter.guess(RENT, EvidenceKind.SCREENSHOT, chat).first().slot.id)
        assertEquals("promise-chat", sorter.guess(RENT, EvidenceKind.SCREENSHOT, chat, promised = true).first().slot.id)
        PACK.playbooks.forEach { book -> assertEquals(book.title, 1, book.elements.sumOf { element -> element.evidence.count { it.holdsPromise } }) }
    }
}
