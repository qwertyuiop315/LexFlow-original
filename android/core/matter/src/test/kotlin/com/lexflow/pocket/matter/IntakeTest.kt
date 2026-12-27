package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.language.PromiseExtractor
import com.lexflow.pocket.model.ChatMessage
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Speaker.ME
import com.lexflow.pocket.model.Speaker.OTHER
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.SpeechAct
import com.lexflow.pocket.model.Transcript
import com.lexflow.pocket.semantics.ExampleClassifier
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class IntakeTest {
    private val intake = Intake(PACK, LIKENESS)
    private val extractor = PromiseExtractor(ExampleClassifier(LIKENESS))

    private val first =
        listOf(
            ME to "李姐，房子我昨天已经搬空了，押金2800什么时候退",
            OTHER to "好的，我看下",
            OTHER to "周五前把2800押金退你",
            ME to "好的谢谢",
        )

    private fun chat(title: String, day: LocalDate, lines: List<Pair<Speaker, String>>): Transcript {
        val start = LocalDateTime.of(day.year, day.month, day.dayOfMonth, 14, 30)
        return Transcript(title, lines.mapIndexed { index, (who, text) -> ChatMessage(who, text, time = start.plusMinutes(index.toLong())) }, start.plusHours(1))
    }

    private fun propose(transcript: Transcript, matters: List<Matter> = emptyList()) = intake.propose(extractor.read(transcript), transcript, matters)

    private fun evidence(id: String, transcript: Transcript) =
        Evidence(id, "聊天截图", EvidenceKind.SCREENSHOT, "分享", text = transcript.messages.joinToString("\n") { it.text })

    @Test
    fun `第一次分享，认出是谁、什么事、答应了什么`() {
        val transcript = chat("房东李姐", START, first)
        val proposal = propose(transcript)
        assertEquals("房东李姐", proposal.counterpart)
        assertEquals("押金", proposal.title)
        assertEquals("rent-deposit", proposal.playbook.id)
        assertNull(proposal.continues)
        assertNull("新事不当成回复", proposal.reply)
        val promise = Intake.promise(proposal.promises.first(), transcript)
        assertEquals(listOf(Money.yuan(2800), DUE, "周五前把2800押金退你"), listOf(promise.amount, promise.due, promise.quote))
        assertEquals(START, promise.saidAt!!.toLocalDate())

        val form = Confirmed("房东李姐", "押金", "rent-deposit", promise, evidence = listOf(evidence("e1", transcript)), placements = listOf("terms" to "promise-chat"))
        val matter = Intake.open(form).fold(Matter("m1")) { now, event -> now.apply(event, Instant.EPOCH) }
        assertEquals(Phase.WAITING, matter.phase(START))
        assertEquals("承诺要能追到是哪张截图", "e1", matter.promise!!.evidence)
        assertEquals(setOf(Placement("e1", "terms", "promise-chat")), matter.placements)
    }

    @Test
    fun `后来再分享，认得出是同一件事，只看新说的话`() {
        val old = chat("房东李姐", START, first)
        val opened = Intake.open(Confirmed("房东李姐", "押金", "rent-deposit", Intake.promise(propose(old).promises.first(), old), evidence = listOf(evidence("e1", old))))
        val matter = (opened + MatterEvent.PursuitStarted + acted("remind", LocalDate.of(2026, 12, 6))).fold(Matter("m1")) { now, event -> now.apply(event, Instant.EPOCH) }

        val later = chat("房东李姐", LocalDate.of(2026, 12, 6), first.takeLast(2) + listOf(ME to "李姐，押金还没收到，方便今天转我吗", OTHER to "最近手头有点紧", OTHER to "再等等吧"))
        val proposal = propose(later, listOf(matter))
        assertEquals("m1", proposal.continues!!.matter.id)
        assertTrue("旧的承诺不再重复提", proposal.promises.none { it.quote == "周五前把2800押金退你" })
        assertEquals(SpeechAct.DELAY, proposal.reply!!.act)
        assertEquals("最近手头有点紧\n再等等吧", proposal.reply!!.text)

        val form = Confirmed(proposal.counterpart, proposal.title, proposal.playbook.id, reply = Reply("r1", proposal.reply!!.text, proposal.reply!!.act, LocalDate.of(2026, 12, 6)), evidence = listOf(evidence("e2", later)))
        val after = Intake.follow(form).fold(matter) { now, event -> now.apply(event, Instant.EPOCH) }
        assertEquals("e2", after.unansweredReply!!.evidence)
    }

    @Test
    fun `别人的聊天不会混进这件事`() {
        val matter = rentStory().matter
        val proposal = propose(chat("健身房王教练", START, listOf(OTHER to "下周一给你办退卡，退你600")), listOf(matter))
        assertNull(proposal.continues)
        assertEquals("prepaid-card", proposal.playbook.id)
    }

    @Test
    fun `对方说已经转了，提醒去核对`() {
        val proposal = propose(chat("房东李姐", DUE, listOf(ME to "押金退了吗", OTHER to "已经转给你了，你看看到账没")))
        assertEquals("已经转给你了，你看看到账没", proposal.saysDone)
    }
}
