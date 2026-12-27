package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.StartPoint
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.SpeechAct
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 从「对方答应」到「了结」走一遍，看每一步的状态和建议。 */
class MatterFlowTest {
    @Test
    fun `到期前只等着，到期才问，没兑现才开始办`() {
        val story = rentStory()
        assertEquals(NextStep.WaitForDue(DUE), story.assess(START).next)
        assertEquals(Phase.DUE_TODAY, story.matter.phase(DUE))
        assertEquals(NextStep.AskOutcome(DUE), story.assess(DUE.plusDays(1)).next)
        story.add(MatterEvent.PursuitStarted)
        assertEquals(Phase.WORKING, story.matter.phase(DUE.plusDays(1)))
        assertEquals("刚过期，先提醒", 1, story.assess(DUE.plusDays(1)).best!!.option.stage)
    }

    @Test
    fun `对方反应不同，推荐的办法跟着变，并说得出原因`() {
        val today = DUE.plusDays(1)
        val story = rentStory().withEvidence().add(MatterEvent.PursuitStarted)
        assertEquals("remind", story.assess(today).best!!.option.id)
        val before = story.add(acted("remind", today)).assess(today)
        val after = story.add(reply(SpeechAct.REFUSE, "押金不退的", today)).assess(today)
        assertTrue(after.next is NextStep.AnswerReply)
        assertTrue("拒绝之后不再推荐提醒：${after.best!!.option.title}", after.best!!.option.id != "remind")
        val change = Impact.between(before, after).single { "推荐的办法" in it.title }
        assertTrue(change.because, change.because.isNotBlank())
    }

    @Test
    fun `对方只肯给一部分，就从提醒换成要扣款明细`() {
        val sent = DUE.plusDays(1)
        val story = rentStory().add(MatterEvent.PursuitStarted).add(acted("remind", sent))
        val before = story.assess(sent.plusDays(1))
        val after = story.add(reply(SpeechAct.PARTIAL, "墙面有点脏，要扣800保洁费，剩下的过几天再说吧", sent.plusDays(1))).assess(sent.plusDays(1))
        assertEquals("ask-breakdown", after.best!!.option.id)
        val change = Impact.between(before, after).single { "推荐的办法" in it.title }
        assertEquals("推荐的办法从「先提醒一次」换成「让对方把扣的钱一笔一笔说清楚」", change.title)
        assertEquals("对方只肯给一部分，要谈的是数，光提醒没有用；对方要扣钱，先请对方把每一笔说清楚、拿出单据", change.because)
    }

    @Test
    fun `对方给了新日期就回到等待，再次食言记得住`() {
        val story =
            rentStory().add(MatterEvent.PursuitStarted).add(acted("remind", DUE.plusDays(1)))
                .add(reply(SpeechAct.PROMISE, "下周三一定转", DUE.plusDays(1)))
                .add(MatterEvent.PromiseRecorded(promise("p2", LocalDate.of(2026, 12, 9))))
        assertEquals(Phase.WAITING, story.matter.phase(LocalDate.of(2026, 12, 6)))
        assertEquals(Phase.OVERDUE, story.matter.phase(LocalDate.of(2026, 12, 10)))
        assertEquals(2, story.matter.promises.size)
        assertEquals(1, story.assess(LocalDate.of(2026, 12, 10)).situation.replyCounts[SpeechAct.PROMISE])
    }

    @Test
    fun `发出后没回复，过了等待期就建议下一步`() {
        val sent = DUE.plusDays(1)
        val story = rentStory().add(MatterEvent.PursuitStarted).add(acted("remind", sent))
        val waiting = story.assess(sent.plusDays(1))
        assertTrue("${waiting.next}", waiting.next is NextStep.WaitForReply)
        assertEquals(8, story.assess(sent.plusDays(8)).situation.silentDays)
    }

    @Test
    fun `容易丢的材料一直提醒到存下或者说明拿不到`() {
        val story = rentStory()
        val soon = checkNotNull(story.assess(START).saveSoon)
        assertTrue(soon.because, soon.because == soon.slot.perishable)
        val next = story.add(MatterEvent.SlotSkipped(soon.element.id, soon.slot.id)).assess(START).saveSoon
        assertTrue("说过拿不到的不再提", next?.slot?.id != soon.slot.id)
        assertNull("了结了就不提了", story.add(MatterEvent.Settled(Outcome.KEPT, DUE)).assess(DUE).saveSoon)
    }

    @Test
    fun `收到一部分钱，还差多少会重新算`() {
        val story = rentStory().add(MatterEvent.PaymentReceived(Money.yuan(1000), DUE))
        assertEquals(Money.yuan(1800), story.matter.outstanding)
        assertEquals("对方只肯退一部分，不等于你同意少要", Money.yuan(2800), story.add(MatterEvent.PromiseRecorded(promise("p2", amount = 1500, partial = true))).matter.amount)
    }

    @Test
    fun `了结之后不再催，重新打开又回到在办`() {
        val story = rentStory().add(MatterEvent.Settled(Outcome.KEPT, DUE))
        assertEquals(NextStep.Nothing, story.assess(DUE.plusDays(3)).next)
        assertEquals(Phase.WORKING, story.add(MatterEvent.Reopened).matter.phase(DUE.plusDays(3)))
    }

    @Test
    fun `期限从催过那天重新起算，并说明原因`() {
        val limited = RENT.timeLimits.first { it.id == "limitation" }
        val story = rentStory()
        val first = Deadlines.of(RENT, story.matter, DUE).first { it.limit.id == limited.id }
        assertEquals(DUE.plusYears(3), first.endsOn)
        val later = Deadlines.of(RENT, story.add(acted("remind", DUE.plusDays(20))).matter, DUE.plusDays(20)).first { it.limit.id == limited.id }
        assertEquals(DUE.plusDays(20).plusYears(3), later.endsOn)
        assertTrue(later.because, "你催过" in later.because)
    }

    @Test
    fun `打电话咨询不算催过对方，也不算应对了回复`() {
        val today = DUE.plusDays(1)
        val story = rentStory().add(MatterEvent.PursuitStarted).add(reply(SpeechAct.DENY, "没有押金这回事", today)).takes("legal-advice", today)
        assertTrue("对方的回复还等着应对", story.assess(today).next is NextStep.AnswerReply)
        assertNull("没有直接找过对方", story.assess(today.plusDays(9)).situation.silentDays)
        val limit = Deadlines.of(RENT, story.matter, today).first { it.limit.id == "limitation" }
        assertTrue("咨询不会让期限重新算：${limit.because}", "你催过" !in limit.because)
    }

    @Test
    fun `咨询完了，原来等的那一步还接着等`() {
        val sent = DUE.plusDays(1)
        val story = rentStory().add(MatterEvent.PursuitStarted).takes("written-notice", sent).takes("legal-advice", sent.plusDays(1))
        val next = story.assess(sent.plusDays(2)).next as NextStep.WaitForReply
        assertEquals("written-notice", next.action.option)
        assertTrue(next.action.direct)
    }

    @Test
    fun `能办的都办过、没有合适的办法时先等结果`() {
        val today = DUE.plusDays(80)
        val story = rentStory().add(MatterEvent.PursuitStarted)
        RENT.questions.forEach { story.add(MatterEvent.QuestionAnswered(it.id, it.options.last().id)) }
        RENT.options.forEach { story.takes(it.id, DUE.plusDays(10)) }
        val assessment = story.assess(today)
        assertNull("不硬推一个：${assessment.ranked.first().option.title}", assessment.best)
        assertEquals(NextStep.WaitForResult, assessment.next)
    }

    @Test
    fun `签收那天不知道就不算期限，填了才算，赶上了就不再催`() {
        val refund = PACK.playbook("refund")!!
        val today = DUE.plusDays(1)
        val story = Story(MatterEvent.Opened("退款", "某某旗舰店", "refund"), MatterEvent.PromiseRecorded(promise())).add(MatterEvent.PursuitStarted)
        assertEquals(listOf("return-window"), Deadlines.unknown(refund, story.matter).map { it.id })
        assertTrue(Deadlines.of(refund, story.matter, today).none { it.limit.id == "return-window" })

        story.add(MatterEvent.DateNoted(StartPoint.RECEIVED_DATE, DUE))
        val near = story.assess(DUE.plusDays(5))
        assertEquals("从签收第二天数起，满七天那天截止", DUE.plusDays(7), near.deadlines.first { it.limit.id == "return-window" }.endsOn)
        assertTrue(near.next is NextStep.MindDeadline)

        val applied = story.takes("platform", DUE.plusDays(5)).assess(DUE.plusDays(5))
        assertTrue(applied.deadlines.first { it.limit.id == "return-window" }.met)
        assertTrue("${applied.next}", applied.next is NextStep.WaitForReply)
        assertTrue(ReminderPlan.of(applied).none { it.kind == ReminderKind.DEADLINE && "七天" in it.title })
    }

    @Test
    fun `过了的期限不算快到了`() {
        val story = Story(MatterEvent.Opened("退款", "某某旗舰店", "refund"), MatterEvent.PromiseRecorded(promise()))
            .add(MatterEvent.PursuitStarted).add(MatterEvent.DateNoted(StartPoint.RECEIVED_DATE, DUE.minusDays(30)))
        val assessment = story.assess(DUE.plusDays(1))
        assertTrue(assessment.next !is NextStep.MindDeadline)
        assertTrue(assessment.ranked.flatMap { it.reasons }.none { "七天退货的期限快到了" in it.text })
    }

    @Test
    fun `存档被改动能发现`() {
        val records = rentStory().add(MatterEvent.PursuitStarted).records
        assertNull(LogChain.firstBroken(records))
        val changed = records.toMutableList().also { it[1] = it[1].copy(payload = it[1].payload.replace("280000", "380000")) }
        assertEquals(2, LogChain.firstBroken(changed))
        assertEquals("删掉中间一条也能发现", 2, LogChain.firstBroken(listOf(records[0], records[2])))
        assertFalse(records[1].digest == records[2].digest)
    }
}
