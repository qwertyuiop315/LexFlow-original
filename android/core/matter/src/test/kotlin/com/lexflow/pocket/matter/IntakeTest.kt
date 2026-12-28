package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.PloySign
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class IntakeTest {
    private val intake = Intake(PACK, LIKENESS)

    @Test
    fun `按内容把处境排个序，都不像时先弄清真假`() {
        fun first(text: String) = intake.propose(video(text = text), null, emptyList()).situations.first().id
        assertEquals("likeness", first("谁把我的脸换到这个视频里了"))
        assertEquals("general", first("今天天气不错"))
        val ad = video(text = "赶紧下单").copy(inspection = inspection(Verdict.CLUES, Basis.MODEL, signs = listOf(PloySign(Ploy.ENDORSEMENT, "专家推荐"))))
        assertEquals("goods", intake.propose(ad, null, emptyList()).situations.first().id)
    }

    @Test
    fun `先看过，再立事，材料按内容放好`() {
        val page = Evidence("s1", "页面截图", EvidenceKind.SCREENSHOT, "短视频", text = "发布于 12-01 评论 20")
        val story = Story(*Intake.look("带货视频", listOf(video(), page)).toTypedArray())
        assertEquals(Phase.LOOKED, story.matter.phase)
        intake.pursue(story.matter, LIKENESS_BOOK).forEach(story::add)
        assertEquals("likeness", story.matter.playbook)
        assertEquals(Placement("s1", "used", "page"), story.matter.placements.single())
    }

    @Test
    fun `老事情的新截图接着往里放，里面是回复就记成回复`() {
        val story = faceStory()
        val shot = Evidence("s2", "聊天截图", EvidenceKind.SCREENSHOT, "微信", text = "不删，你去告吧")
        assertEquals("都和「某某好物」有关", intake.propose(shot, "某某好物", listOf(story.matter)).continues?.reasons?.single())
        intake.attach(story.matter, listOf(shot), Reply("r1", "不删，你去告吧", Stance.REFUSE, START)).forEach(story::add)
        assertEquals("s2", story.matter.lastReply?.evidence)
        assertTrue(story.assess().next is NextStep.AnswerReply)
        assertNull(intake.propose(shot, "快递", listOf(story.matter)).continues)
    }

    @Test
    fun `没有名字的内容，用开头几个字或来历称呼它`() {
        assertEquals("短视频里的视频", Intake.title(video().inspection!!, "短视频", null))
        assertEquals("妈，我手机摔坏了，用同学的号给你…", Intake.title(video().inspection!!, "微信", "嗯\n妈，我手机摔坏了，用同学的号给你发的"))
    }
}
