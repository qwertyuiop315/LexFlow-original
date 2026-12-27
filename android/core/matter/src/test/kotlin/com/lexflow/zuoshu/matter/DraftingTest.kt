package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.DraftForm
import com.lexflow.zuoshu.knowledge.Tone
import com.lexflow.zuoshu.model.Money
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class DraftingTest {
    private val drafting = Drafting(PACK, RENT)
    private val checker = DraftChecker(PACK)
    private val today = DUE.plusDays(10)

    @Test
    fun `模板的三种写法`() {
        val values = mapOf("a" to "甲", "b" to null, "c" to "丙")
        assertEquals("甲", Template.render("{{a}}{{b}}", values).text)
        assertEquals("有甲丙", Template.render("{{#a}}有{{a}}{{#c}}{{c}}{{/c}}{{/a}}{{#b}}没有{{/b}}", values).text)
        assertEquals("空", Template.render("{{^b}}空{{/b}}{{^a}}不显示{{/a}}", values).text)
        assertEquals(setOf("a"), Template.render("{{a}}{{b}}", values).used.keys)
        try {
            Template.render("{{#a}}没有结束", values)
            fail("应当报错")
        } catch (_: IllegalArgumentException) {
        }
    }

    @Test
    fun `每个剧本的每份文稿都写得出来，且通过核对`() {
        PACK.playbooks.forEach { book ->
            val story = Story(MatterEvent.Opened(book.subject, "对方", book.id), MatterEvent.PromiseRecorded(promise()))
            book.drafts.forEach { template ->
                template.tones.keys.forEach { tone ->
                    val draft = Drafting(PACK, book).compose(template, story.matter, tone, today, Author("我", "电话见聊天", "幸福路"))
                    val label = "${book.id}/${template.id}/$tone"
                    assertTrue("$label 还有没替换的变量：${draft.text}", "{{" !in draft.text)
                    val problems = checker.check(draft.text, story.matter, today).filter { it.severity == Severity.MUST_FIX }
                    assertTrue("$label：$problems", problems.isEmpty())
                    if (template.form == DraftForm.MESSAGE) assertTrue("$label 太长：${draft.text.length}", draft.text.length <= 260)
                }
            }
        }
    }

    @Test
    fun `文书里的法条都查得到，短消息不堆法条`() {
        val document = RENT.drafts.first { it.form == DraftForm.DOCUMENT }
        val draft = drafting.compose(document, rentStory().matter, Tone.FIRM, today)
        assertTrue(draft.laws.isNotEmpty() && draft.laws.all { PACK.article(it) != null })
        assertTrue(drafting.compose(RENT.draft("remind")!!, rentStory().matter, Tone.GENTLE, today).laws.isEmpty())
    }

    @Test
    fun `事实变了，旧稿子会提示更新`() {
        val story = rentStory().add(MatterEvent.PursuitStarted)
        val draft = drafting.compose(RENT.draft("remind")!!, story.matter, Tone.GENTLE, today)
        val before = story.add(MatterEvent.DraftSaved(draft)).assess(today)
        val after = story.add(MatterEvent.PaymentReceived(Money.yuan(1000), today)).assess(today)
        val change = Impact.between(before, after).single { "需要更新" in it.title }
        assertEquals("金额从「2800 元」变成「1800 元」", change.because)
    }

    @Test
    fun `对不上记录的金额和日期、查不到的法条、危险的话都会标出来`() {
        fun messages(text: String) = checker.check(text, rentStory().matter, today).map { it.message }
        assertTrue(messages("请退还押金 2800 元，说好 2026 年 12 月 4 日前退").isEmpty())
        assertTrue(messages("请退还押金 3800 元").single().contains("3800 元"))
        assertTrue(messages("你在 2026 年 11 月 2 日答应过").single().contains("请核对"))
        assertTrue(messages("根据《中华人民共和国民法典》第九千条").single().contains("请核对条号"))
        assertTrue(messages("根据《押金保护法》你要赔偿").single().contains("法规库里查不到"))
        assertTrue("《退还押金通知》这种文稿名不算法规", messages("详见《退还押金通知》").isEmpty())
        assertTrue(messages("再不退我就发到网上曝光你").single().contains("敲诈勒索"))
        assertTrue(messages("搬走日期 ＿＿＿＿ 年 ＿＿ 月 ＿＿ 日").single().contains("还没填"))
    }
}
