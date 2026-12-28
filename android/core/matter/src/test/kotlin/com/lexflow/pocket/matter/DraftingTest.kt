package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class DraftingTest {
    private val drafting = Drafting(PACK, LIKENESS_BOOK)
    private val checker = DraftChecker(PACK)
    private val notice = LIKENESS_BOOK.draft("notice")!!
    private val ask = LIKENESS_BOOK.draft("ask")!!

    private fun write(story: Story) = drafting.compose(notice, story.matter, Tone.FIRM, START, Author("示例姓名", "示例邮箱"))

    @Test
    fun `模板的三种写法`() {
        val values = mapOf("a" to "甲", "b" to null, "c" to "丙")
        assertEquals("没有值的留一道横线", "甲＿＿＿＿", Template.render("{{a}}{{b}}", values).text)
        assertEquals("有甲丙", Template.render("{{#a}}有{{a}}{{#c}}{{c}}{{/c}}{{/a}}{{#b}}没有{{/b}}", values).text)
        assertEquals("空", Template.render("{{^b}}空{{/b}}{{^a}}不显示{{/a}}", values).text)
        assertEquals(setOf("a"), Template.render("{{a}}{{b}}", values).used.keys)
        assertThrows(IllegalArgumentException::class.java) { Template.render("{{#a}}没有结束", values) }
    }

    @Test
    fun `只有采纳了的证据卡才写进文书，材料带上指纹`() {
        val marked = write(faceStory(video(Verdict.DECLARED, Basis.MARK, Basis.MODEL)).withPage()).text
        assertTrue(marked, "鉴别情况：写明是 AI 生成（文件标识：看到的内容）" in marked)
        assertTrue(marked, "1. 文件标识：看到的内容（不能判断的）" in marked && "模型" !in marked)
        assertTrue(marked, "带货视频（SHA-256：$SHA）" in marked)
        val clues = write(faceStory().withPage()).text
        assertTrue("只有线索时不说成是 AI", "有 AI 生成的线索，还没有确认" in clues && "可以核对的依据" !in clues)
        assertTrue("没看出来就不写", "鉴别情况" !in write(faceStory(video(Verdict.NOTHING))).text)
    }

    @Test
    fun `文书列出支撑要求的法条，短消息不堆法条`() {
        val draft = write(faceStory().withPage().place("is-me", "own-photo"))
        assertEquals(listOf("civil-1195", "civil-1019"), draft.laws)
        assertTrue("《中华人民共和国民法典》第一千零一十九条" in draft.text)
        assertTrue(drafting.compose(ask, faceStory().matter, Tone.GENTLE, START).laws.isEmpty())
    }

    @Test
    fun `写稿前先问缺的事实，填了的写进去，没填的留空`() {
        val story = faceStory()
        assertEquals(listOf("link", "found_on"), drafting.missingFacts(notice, story.matter).map { it.id })
        assertTrue("＿＿" in write(story).text)
        story.add(MatterEvent.FactNoted("link", "https://example.invalid/v/1")).add(MatterEvent.FactNoted("found_on", "2026-12-01"))
        val text = write(story).text
        assertTrue(text, "侵权内容：https://example.invalid/v/1" in text && "发现时间：2026年12月1日" in text)
        assertTrue(drafting.missingFacts(notice, story.matter).isEmpty())
    }

    @Test
    fun `事实或鉴别结果变了，旧稿子会提示更新`() {
        val story = faceStory().add(MatterEvent.FactNoted("link", "https://example.invalid/v/1"))
        val before = story.add(MatterEvent.DraftSaved(write(story))).assess()
        story.add(MatterEvent.FactNoted("link", "https://example.invalid/v/2"))
        story.add(MatterEvent.Inspected("v1", inspection(Verdict.DECLARED, Basis.MARK)))
        val change = Impact.between(before, story.assess()).single { "需要更新" in it.title }
        assertTrue(change.because, "视频地址从「https://example.invalid/v/1」变成「https://example.invalid/v/2」" in change.because && "鉴别结果从" in change.because)
    }

    @Test
    fun `对不上记录的金额和日期、查不到的法条、危险的话都会标出来`() {
        val story = faceStory(video(text = "只要 199 元")).add(MatterEvent.FactNoted("loss", "5000")).add(MatterEvent.FactNoted("found_on", "2026-11-20"))
        fun messages(text: String) = checker.check(text, story.matter, START).map { it.message }
        assertTrue(messages("我在 2026 年 11 月 20 日发现，售价 199 元，请赔偿 5000 元").isEmpty())
        assertTrue(messages("请赔偿 3800 元").single().contains("3800 元"))
        assertTrue(messages("你在 2026 年 11 月 2 日答应过").single().contains("请核对"))
        assertTrue(messages("根据《中华人民共和国民法典》第九千条").single().contains("请核对条号"))
        assertTrue(messages("根据《人工智能赔偿法》你要赔偿").single().contains("法规库里查不到"))
        assertTrue(messages("再不赔钱我就发到网上曝光你").single().contains("敲诈勒索"))
        assertTrue(messages("发现日期 ＿＿＿＿ 年 ＿＿ 月 ＿＿ 日").single().contains("还没填"))
    }

    @Test
    fun `法条换个写法照样核对，写对的不误拦`() {
        fun levels(text: String) = checker.check(text, faceStory().matter, START).map { it.severity }
        listOf(
            "根据《民法典》第1019条，请删除",
            "根据《民法典》第一千零一十九条第一款，请删除",
            "根据民法典第一千零一十九条、第1195条第（二）项，请删除",
            "按平台规则第三条处理",
            "这个办法第一条就说了",
        ).forEach { assertEquals(it, emptyList<Severity>(), levels(it)) }
        listOf("根据民法典第九千条", "《民法典》第一千零一十九条第一款、第九千条", "依照人工智能赔偿法第三条", "根据《民法典》第 9000 条").forEach { assertEquals(it, listOf(Severity.MUST_FIX), levels(it)) }
        assertEquals(listOf(Severity.WARNING), levels("根据该法第三条，请删除"))
    }

    @Test
    fun `鉴别结果不能说得比实际更满`() {
        fun check(verdict: Verdict, text: String) = checker.check(text, faceStory(video(verdict)).matter, START).map { it.severity }
        assertEquals(listOf(Severity.MUST_FIX), check(Verdict.DECLARED, "经专业鉴定，该视频为 AI 合成"))
        assertEquals(listOf(Severity.WARNING), check(Verdict.CLUES, "这段视频就是 AI 换脸"))
        assertTrue(check(Verdict.DECLARED, "这段视频就是 AI 换脸").isEmpty())
        assertTrue(check(Verdict.CLUES, "这段视频疑似 AI 合成，请平台核实").isEmpty())
    }
}
