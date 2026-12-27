package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.StartPoint
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.SpeechAct
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RemindersTest {
    private fun plan(story: Story) = ReminderPlan.of(story.assess(START))

    @Test
    fun `到期那天提醒一次，推迟后改到那天`() {
        val due = plan(rentStory()).single()
        assertEquals(DUE.atTime(10, 0), due.at)
        assertEquals("房东李姐答应今天退押金 2800 元", due.title)
        assertEquals(DUE.plusDays(1).atTime(10, 0), plan(rentStory().add(MatterEvent.Snoozed(DUE.plusDays(1)))).single().at)
    }

    @Test
    fun `关机错过、第二天补弹的，不说「今天」`() {
        val late = ReminderPlan.of(rentStory().assess(DUE.plusDays(1))).single()
        assertEquals("房东李姐答应 ${DUE.monthValue} 月 ${DUE.dayOfMonth} 日退押金 2800 元", late.title)
    }

    @Test
    fun `开始处理之后，等到期没回复才提醒；回复了就不再提醒`() {
        val story = rentStory().add(MatterEvent.PursuitStarted).add(acted("remind", DUE.plusDays(1), wait = 3))
        assertEquals(DUE.plusDays(4).atTime(10, 0), plan(story).first { it.kind == ReminderKind.NO_REPLY }.at)
        assertTrue(plan(story).none { it.kind == ReminderKind.DUE })
        assertTrue(plan(story.add(reply(SpeechAct.DELAY, "再等等", DUE.plusDays(2)))).none { it.kind == ReminderKind.NO_REPLY })
    }

    @Test
    fun `投诉之后问的是有没有结果，不是对方回没回`() {
        val sent = DUE.plusDays(20)
        val story = rentStory().add(MatterEvent.PursuitStarted).takes("housing-complaint", sent)
        val asked = ReminderPlan.of(story.assess(sent)).first { it.kind == ReminderKind.NO_REPLY }
        assertEquals("「向当地房产管理部门反映」有结果了吗？", asked.title)
        assertEquals(sent.plusDays(10).atTime(10, 0), asked.at)
        assertTrue("只是打电话咨询，不用等谁", ReminderPlan.of(rentStory().add(MatterEvent.PursuitStarted).takes("legal-advice", sent).assess(sent)).none { it.kind == ReminderKind.NO_REPLY })
    }

    @Test
    fun `期限本身只有几天的，不提醒起算以前的日子`() {
        val story = Story(MatterEvent.Opened("退款", "某某旗舰店", "refund"), MatterEvent.PromiseRecorded(promise()))
            .add(MatterEvent.PursuitStarted).add(MatterEvent.DateNoted(StartPoint.RECEIVED_DATE, DUE))
        val days = ReminderPlan.of(story.assess(DUE)).filter { it.kind == ReminderKind.DEADLINE && "七天" in it.title }.map { it.at.toLocalDate() }
        assertEquals(listOf(DUE.plusDays(6)), days)
    }

    @Test
    fun `了结之后不再打扰`() = assertTrue(plan(rentStory().add(MatterEvent.Settled(Outcome.KEPT, DUE))).isEmpty())

    @Test
    fun `到账和新消息的通知能对上，付款和无关的通知不理会`() {
        val matters = listOf(rentStory().add(MatterEvent.PursuitStarted).add(acted("remind", DUE.plusDays(1))).matter)
        assertEquals(Money.yuan(2800), (SignalReader.read("支付宝", "李**向你转账2800.00元", matters) as Signal.LooksPaid).amount)
        assertTrue(SignalReader.read("房东李姐", "在忙，晚点说", matters) is Signal.NewMessage)
        assertNull(SignalReader.read("支付宝", "付款成功，支出2800.00元", matters))
        assertNull(SignalReader.read("天气", "明天降温", matters))
        assertNull("还没开始处理时，对方发消息不提醒", SignalReader.read("房东李姐", "早", listOf(rentStory().matter)))
    }
}
