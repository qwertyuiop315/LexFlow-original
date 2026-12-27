package com.lexflow.pocket.matter

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UnderstandingTest {
    @Test
    fun `用大白话能找到对应的法条`() {
        val search = LawSearch(PACK, LIKENESS)
        assertEquals("civil-1019", search.search("我的照片被人拿去换脸，能告吗").first().article.id)
        assertEquals("说明里没提到脸，靠常见问法找到", "civil-1019", search.search("别人用我的脸做视频").first().article.id)
        assertEquals("没写常见问法的条文，只看说明", "consumer-25", search.search("网购几天之内能退").first().article.id)
        assertTrue(search.search("明天降温吗").isEmpty())
    }

    @Test
    fun `新截图能对上已有的事，对不上就当新事`() {
        val matcher = MatterMatcher(LIKENESS)
        val story = faceStory(video(text = "全场 199 元两件包邮\n这款面膜我自己也在用"))
        fun guess(sha: String?, title: String?, text: String) = matcher.guess(sha, title, text, listOf(story.matter))
        assertEquals("就是同一个文件，之前看过", guess(SHA, null, "")!!.reasons.single())
        assertEquals("都和「某某好物」有关", guess(null, "某某好物", "您好，请问有什么可以帮您")!!.reasons.single())
        assertEquals(listOf("都提到了 199 元", "说的内容很接近"), guess(null, null, "这款面膜我自己也在用\n只要 199 元")!!.reasons)
        assertNull(guess(null, "房产中介", "周末有空看房吗"))
        story.add(MatterEvent.Settled(Outcome.SOLVED, START))
        assertNull("已经了结的不再往里归", guess(SHA, "某某好物", ""))
    }
}
