package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 一件事从送检走到了结，每一步该给出什么。 */
class MatterFlowTest {
    @Test
    fun `只是看看的不催办，选了处境先问最要紧的问题`() {
        val story = Story(MatterEvent.Opened("带货视频"), MatterEvent.EvidenceAdded(video()))
        assertEquals(Phase.LOOKED, story.matter.phase)
        assertEquals(NextStep.ChooseSituation, story.assess().next)
        story.add(MatterEvent.SituationChosen("likeness", "肖像被盗用"))
        assertEquals("allowed", (story.assess().next as NextStep.Answer).question.id)
        story.add(MatterEvent.QuestionAnswered("allowed", "no"))
        assertEquals("先存证", "keep", story.option())
    }

    @Test
    fun `存好页面、联系发布者、被拒绝，建议跟着换到平台通知`() {
        val story = faceStory().withPage()
        story.add(MatterEvent.QuestionAnswered("selling", "yes"))
        assertEquals("message", story.option())
        story.takes("message", START)
        assertEquals(START.plusDays(3), (story.assess().next as NextStep.WaitForReply).until)
        val before = story.assess(START.plusDays(1))
        story.add(reply(Stance.REFUSE, "不删，随便告", START.plusDays(1)))
        val after = story.assess(START.plusDays(1))
        assertEquals("notice", (after.next as NextStep.AnswerReply).guide?.suggest)
        val changes = Impact.between(before, after)
        assertTrue("$changes", changes.none { "期限" in it.title })
        assertEquals("notice", after.best?.option?.id)
        assertTrue("对方刚回的话是推荐的理由之一", after.best!!.support.any { it.text == (after.next as NextStep.AnswerReply).guide?.meaning })
        story.takes("notice", START.plusDays(1))
        assertTrue(story.assess(START.plusDays(2)).next is NextStep.WaitForReply)
        story.add(MatterEvent.Settled(Outcome.SOLVED, START.plusDays(5)))
        assertEquals(NextStep.Nothing, story.assess(START.plusDays(6)).next)
    }

    @Test
    fun `拒绝两次就建议起诉，并说得出为什么`() {
        val story = faceStory().withPage().place("is-me", "own-photo").takes("message", START)
        val before = story.add(reply(Stance.REFUSE, "不删", START.plusDays(1))).assess(START.plusDays(1))
        val after = story.add(reply(Stance.REFUSE, "别烦我", START.plusDays(2))).assess(START.plusDays(2))
        val change = Impact.between(before, after).single()
        assertEquals("推荐的办法从「给平台发侵权通知」换成「去法院起诉」", change.title)
        assertEquals("谈了两次都不肯", change.because)
    }

    @Test
    fun `起诉期限从发现那天算，联系过对方就重新算`() {
        val story = faceStory().withPage()
        assertEquals("three-years", Deadlines.unknown(LIKENESS_BOOK, story.matter).single().id)
        story.add(MatterEvent.FactNoted("found_on", "2026-12-01"))
        val first = story.assess().deadlines.single()
        assertEquals(START.plusYears(3), first.endsOn)
        assertEquals("从发现的日子（2026 年 12 月 1 日）起算", first.because)
        val again = story.takes("message", START.plusDays(10)).assess(START.plusDays(10)).deadlines.single()
        assertEquals(START.plusDays(10).plusYears(3), again.endsOn)
        assertTrue(again.because.startsWith("你向对方提过要求"))
        assertFalse("找对方要不算已经起诉", again.met)
        val late = story.assess(again.endsOn.minusDays(5))
        assertEquals("three-years", (late.next as NextStep.MindDeadline).deadline.limit.id)
        assertEquals("快到期时起诉排到最前", "court", late.best?.option?.id)
    }

    @Test
    fun `已经过期的再催也不会重新算，对方过期后答应处理的才算`() {
        val story = faceStory().withPage().add(MatterEvent.FactNoted("found_on", "2026-12-01"))
        val over = START.plusYears(3).plusDays(1)
        val expired = story.takes("message", over).assess(over).deadlines.single()
        assertEquals(START.plusYears(3) to -1, expired.endsOn to expired.daysLeft)
        val agreed = story.add(reply(Stance.AGREE, "我来处理", over.plusDays(1))).assess(over.plusDays(1)).deadlines.single()
        assertEquals(over.plusDays(1).plusYears(3), agreed.endsOn)

        val between = faceStory().withPage().add(MatterEvent.FactNoted("found_on", "2026-12-01")).takes("message", START.plusYears(2)).takes("message", START.plusYears(4))
        assertEquals("没过期时一次次催，一次次往后算", START.plusYears(7), between.assess(START.plusYears(4)).deadlines.single().endsOn)
    }

    @Test
    fun `对方回过话就不算一直没回，我再去找才重新数`() {
        val story = faceStory().withPage().takes("message", START)
        fun silent(day: Int) = Situation(LIKENESS_BOOK, story.matter, START.plusDays(day.toLong())).silentDays
        assertEquals(5, silent(5))
        story.add(reply(Stance.REFUSE, "不删", START.plusDays(5))).takes("notice", START.plusDays(6))
        assertNull("回过了，后来去找平台不算找他", silent(20))
        story.takes("message", START.plusDays(20))
        assertEquals(3, silent(23))
    }

    @Test
    fun `七天退货在期限内申请了，就不再催`() {
        val story = Story(MatterEvent.Opened("地垫", "goods", "某某旗舰店"), MatterEvent.FactNoted("received_on", "2026-12-01"))
        assertTrue(story.assess().next is NextStep.MindDeadline)
        story.takes("return", START.plusDays(2))
        assertTrue(story.assess(START.plusDays(3)).deadlines.single().met)
        assertTrue(story.assess(START.plusDays(3)).next is NextStep.WaitForReply)
    }

    @Test
    fun `工作台复核过的，以复核为准；指纹对不上的不收`() {
        val story = faceStory()
        val before = story.assess()
        assertEquals(Verdict.CLUES, story.matter.finding?.verdict)
        fun review(sha: String) = MatterEvent.AdviceReceived("王律师", "复核了原文件", reviews = listOf(Review("v1", sha, Verdict.DECLARED, listOf(card(Basis.MARK)))))
        assertEquals("不是同一个文件", Verdict.CLUES, story.add(review("b".repeat(64))).matter.finding?.verdict)
        val after = story.add(review(SHA)).assess()
        assertEquals(Verdict.DECLARED, after.matter.finding?.verdict)
        val change = Impact.between(before, after).first()
        assertEquals("鉴别结果从「有 AI 线索」变为「写明是 AI 生成」", change.title)
        assertEquals("工作台复核过原文件", change.because)
    }

    @Test
    fun `鉴别结果放进不同的处境，作用和说法不一样`() {
        val declared = faceStory(video(Verdict.DECLARED, Basis.MARK)).assess()
        assertEquals("能说明是合成的", declared.role?.title)
        assertEquals(2, declared.nature.size)
        val clues = faceStory().assess()
        assertEquals("只能提示可能是合成的", clues.role?.title)
        assertEquals("没写明是 AI 的，不显示那一条", 1, clues.nature.size)
    }

    @Test
    fun `模型估计默认不写进文书，用户勾了才写`() {
        val story = faceStory(video(Verdict.CLUES, Basis.VISIBLE, Basis.MODEL))
        assertTrue(story.matter.adoptedCards(story.matter.finding!!).isEmpty())
        story.add(MatterEvent.CardsAdopted("v1", setOf("model")))
        assertEquals(listOf("model"), story.matter.adoptedCards(story.matter.finding!!).map { it.id })
        val marked = faceStory(video(Verdict.DECLARED, Basis.MARK, Basis.MODEL)).matter
        assertEquals("能当场核对的默认写", listOf("mark"), marked.adoptedCards(marked.finding!!).map { it.id })
    }

    @Test
    fun `会消失的材料提醒先存，说了拿不到就不再催`() {
        val story = faceStory()
        assertEquals("page", story.assess().saveSoon?.slot?.id)
        story.add(MatterEvent.SlotSkipped("used", "page"))
        assertNull(story.assess().saveSoon)
    }

    @Test
    fun `换一类处境，材料和事实还在，问题重新问`() {
        val story = faceStory().withPage().add(MatterEvent.FactNoted("found_on", "2026-12-01")).add(MatterEvent.SituationChosen("goods", "买到假货"))
        assertEquals(2, story.matter.evidence.size)
        assertEquals("2026-12-01", story.matter.facts["found_on"])
        assertTrue(story.matter.answers.isEmpty() && story.matter.placements.isEmpty())
    }

    @Test
    fun `记录被改过能查出来`() {
        val story = faceStory()
        assertNull(LogChain.firstBroken(story.records))
        val changed = story.records.toMutableList().also { it[1] = it[1].copy(at = Instant.ofEpochSecond(1)) }
        assertEquals("从被改的那条起就对不上", 2, LogChain.firstBroken(changed))
    }

    @Test
    fun `核对过的材料才算数，鉴别结果按结论定力度`() {
        fun share(verdict: Verdict) = faceStory(video(verdict)).assess().board.elements.single { it.element.id == "fake" }.coverage
        assertEquals(0.85, share(Verdict.DECLARED), 1e-9)
        assertEquals("只有线索，剧本写得再有力也只算较弱", 0.3, share(Verdict.CLUES), 1e-9)
        assertEquals(0.0, share(Verdict.NOTHING), 1e-9)
        assertTrue(faceStory().assess().board.gaps.none { EvidenceKind.FINDING in it.slot.kinds })
    }

    private fun Story.option() = (assess().next as NextStep.Act).choice.option.id
}
