package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.Strength
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class EvidenceBoardTest {
    private val sorter = EvidenceSorter(LIKENESS)

    @Test
    fun `材料越多越齐，但不会超过一`() {
        val none = faceStory().assess().board
        val one = faceStory().withPage().assess().board
        val two = faceStory().withPage().place("used", "notary").assess().board
        assertTrue("${none.ready} < ${one.ready} < ${two.ready} < 1", none.ready < one.ready && one.ready < two.ready && two.ready < 1)
        assertTrue("used" in none.missing && "used" !in one.missing)
    }

    @Test
    fun `只有一份力度一般的材料，不说够了；补上另一份，或者本来就没有别的可补，才算够`() {
        val element = LIKENESS_BOOK.elements.first()
        val slot = element.evidence.first()

        fun status(vararg slots: Pair<Strength, Boolean>) =
            ElementStatus(element, slots.map { (strength, filled) -> SlotStatus(slot, if (filled) listOf(video()) else emptyList(), strength) }).proven
        assertFalse("朋友说一句「这是你吧」还不够", status(Strength.STRONG to false, Strength.MEDIUM to true))
        assertTrue("两份互相印证", status(Strength.MEDIUM to true, Strength.MEDIUM to true))
        assertTrue("一份有力的", status(Strength.STRONG to true, Strength.MEDIUM to false))
        assertTrue("只要求这一份", status(Strength.MEDIUM to true))
        assertFalse("模型给的线索再单独也不够", status(Strength.WEAK to true))
    }

    @Test
    fun `会消失的重要材料排在最前面`() {
        val first = faceStory().assess().board.gaps.first()
        assertEquals("page", first.slot.id)
        assertEquals("对方随时可能删掉", first.because)
    }

    @Test
    fun `按文字猜材料归类，并给出依据`() {
        val guess = sorter.guess(LIKENESS_BOOK, EvidenceKind.SCREENSHOT, "某某好物 发布于 12-01\n关注 评论 218").first()
        assertEquals("page", guess.slot.id)
        assertTrue(guess.because, "发布于" in guess.because)
        assertTrue(sorter.guess(LIKENESS_BOOK, EvidenceKind.SCREENSHOT, "今天天气不错").isEmpty())
    }
}
