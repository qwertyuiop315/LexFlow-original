package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.SpeechAct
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
        assertTrue("${waiting.next}", waiting.next is NextStep.WaitForReply || waiting.next is NextStep.SaveEvidence)
        assertEquals(8, story.assess(sent.plusDays(8)).situation.silentDays)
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
    fun `存档被改动能发现`() {
        val records = rentStory().add(MatterEvent.PursuitStarted).records
        assertNull(LogChain.firstBroken(records))
        val changed = records.toMutableList().also { it[1] = it[1].copy(payload = it[1].payload.replace("280000", "380000")) }
        assertEquals(2, LogChain.firstBroken(changed))
        assertEquals("删掉中间一条也能发现", 2, LogChain.firstBroken(listOf(records[0], records[2])))
        assertFalse(records[1].digest == records[2].digest)
    }
}
