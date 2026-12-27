package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.DraftForm
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.model.Money
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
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
    fun `文书只列支撑要求的法条，不列办手续的规定`() {
        PACK.playbooks.forEach { book ->
            val story = Story(MatterEvent.Opened(book.subject, "对方", book.id), MatterEvent.PromiseRecorded(promise()))
            book.drafts.filter { it.form == DraftForm.DOCUMENT }.forEach { template ->
                val draft = Drafting(PACK, book).compose(template, story.matter, Tone.FIRM, today, positions = book.positions)
                assertEquals("${book.id}/${template.id}", book.positions.flatMap { it.laws }.toSet(), draft.laws.toSet())
            }
        }
    }

    @Test
    fun `事情发生的地方和自己的住址各填各的`() {
        val notice = RENT.draft("written-notice")!!
        val lawsuit = RENT.draft("lawsuit")!!
        val story = rentStory().add(MatterEvent.PlaceNoted("示例路 1 号 301 室"))
        val me = Author("我", "电话见聊天", "学苑路 5 号")
        assertTrue(Drafting.needsPlace(notice))
        assertTrue("示例路1号301室" in drafting.compose(notice, story.matter, Tone.FIRM, today, me).text)
        val text = drafting.compose(lawsuit, story.matter, Tone.FIRM, today, me).text
        assertTrue(text, "学苑路" in text && "示例路" in text)
        assertTrue("没填就留空，不拿别的地址顶上", "＿＿＿＿" in drafting.compose(lawsuit, rentStory().matter, Tone.FIRM, today).text)
    }

    @Test
    fun `从合同里认出房屋地址，双方自己的住址不算`() {
        fun found(text: String) = PlaceFinder.find(rentStory().add(MatterEvent.EvidenceAdded(Evidence("e1", "房屋租赁合同", EvidenceKind.PHOTO, "相册", text = text))).matter)
        val contract = "甲方（出租方）住址：示例市甲路 9 号\n一、房屋坐落：示例市示例区示例路 1 号 2 单元 301 室。\n二、租期"
        assertEquals(FoundPlace("示例市示例区示例路 1 号 2 单元 301 室", "房屋租赁合同"), found(contract))
        assertEquals("示例区创业路 8 号二楼", found("工作地点：示例区创业路 8 号二楼，每天四小时")?.place)
        assertNull("只有双方的住址", found("甲方住址：示例市甲路 9 号\n乙方住址：示例市乙路 3 号"))
        assertNull("说的不是具体地方", found("工作地点：由甲方根据需要统一安排"))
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
