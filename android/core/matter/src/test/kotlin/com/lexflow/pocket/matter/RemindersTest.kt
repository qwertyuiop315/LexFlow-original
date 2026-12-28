package com.lexflow.pocket.matter

import com.lexflow.pocket.model.Stance
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class RemindersTest {
    private fun Story.reminders() = ReminderPlan.of(assess())

    @Test
    fun `联系过对方，等到期没回复才提醒；回复了就不再提醒`() {
        val story = faceStory().takes("message", START)
        val asked = story.reminders().single { it.kind == ReminderKind.NO_REPLY }
        assertEquals(START.plusDays(3).atTime(10, 0), asked.at)
        assertEquals("某某好物一直没有回复", asked.title)
        assertTrue(story.add(reply(Stance.DELAY, "再等等", START.plusDays(2))).reminders().none { it.kind == ReminderKind.NO_REPLY })
    }

    @Test
    fun `找平台之后问的是有没有结果；推迟后改到那天`() {
        val story = faceStory().takes("notice", START)
        assertEquals("「给平台发侵权通知」有结果了吗？", story.reminders().single().title)
        assertEquals(START.plusDays(9).atTime(10, 0), story.add(MatterEvent.Snoozed(START.plusDays(9))).reminders().single().at)
        assertTrue("只是存证，不用等谁", faceStory().takes("keep", START).reminders().isEmpty())
    }

    @Test
    fun `期限本身只有几天的，不提醒起算以前的日子`() {
        val story = Story(MatterEvent.Opened("地垫", "goods"), MatterEvent.FactNoted("received_on", "$START"))
        assertEquals(listOf(START.plusDays(6)), story.reminders().map { it.at.toLocalDate() })
    }

    @Test
    fun `只是看过的和已经了结的不打扰`() {
        assertTrue(Story(MatterEvent.Opened("带货视频")).reminders().isEmpty())
        assertTrue(faceStory().takes("message", START).add(MatterEvent.Settled(Outcome.SOLVED, START)).reminders().isEmpty())
    }
}
