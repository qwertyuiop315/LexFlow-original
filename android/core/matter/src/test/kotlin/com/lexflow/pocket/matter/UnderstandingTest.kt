package com.lexflow.pocket.matter

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UnderstandingTest {
    @Test
    fun `用大白话能找到对应的法条`() {
        val search = LawSearch(PACK, LIKENESS)
        fun top(question: String) = search.search(question).map { "${PACK.cite(it.article.id)} ${"%.2f".format(it.score)}" }
        QUESTIONS.forEach { (question, article) ->
            assertTrue("$question → ${top(question)}", search.search(question).any { it.article.id == article })
        }
    }

    @Test
    fun `新截图能对上已有的事，对不上就当新事`() {
        val matcher = MatterMatcher(LIKENESS)
        val matter = rentStory().matter
        val same = matcher.guess("房东李姐", listOf("在吗", "再等两天行不行"), listOf(matter))!!
        assertEquals("都是和「房东李姐」的聊天", same.reasons.single())
        val byContent = matcher.guess(null, listOf("押金我查了一下", "是2800块对吧"), listOf(matter))!!
        assertEquals(listOf("都提到了 2800 元", "都在说「押金」"), byContent.reasons)
        assertNull(matcher.guess("健身房小王", listOf("课程余额 3200 可以退"), listOf(matter)))
        assertNull("已经了结的不再往里归", matcher.guess("房东李姐", listOf("押金"), listOf(rentStory().add(MatterEvent.Settled(Outcome.KEPT, DUE)).matter)))
    }

    private companion object {
        val QUESTIONS = mapOf("房子正常住旧了，房东能扣押金吗" to "civil-710", "欠条上没写还款日期，什么时候能要" to "civil-675")
    }
}
