package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.EvidenceKind
import org.junit.Assert.assertEquals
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
