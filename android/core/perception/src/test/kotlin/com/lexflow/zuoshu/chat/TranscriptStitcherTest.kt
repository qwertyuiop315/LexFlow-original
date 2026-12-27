package com.lexflow.zuoshu.chat

import com.lexflow.zuoshu.model.ChatMessage
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.model.Speaker.ME
import com.lexflow.zuoshu.model.Speaker.OTHER
import com.lexflow.zuoshu.model.Transcript
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class TranscriptStitcherTest {
    private val captured = LocalDateTime.of(2026, 12, 3, 21, 40)

    private fun part(vararg lines: Pair<Speaker, String>) =
        Transcript("房东李姐", lines.map { (speaker, text) -> ChatMessage(speaker, text) }, captured)

    private val first = part(ME to "押金什么时候退呀", OTHER to "这两天就转给你", ME to "好的，那我等你消息")
    private val second = part(OTHER to "这两天就转给你", ME to "好的，那我等你消息", OTHER to "最近手头有点紧")
    private val third = part(OTHER to "最近手头有点紧", ME to "已经过了一周了，麻烦尽快处理")

    @Test
    fun `去掉两张图重复的消息`() {
        val stitched = TranscriptStitcher.stitch(listOf(first, second, third))
        assertEquals(
            listOf("押金什么时候退呀", "这两天就转给你", "好的，那我等你消息", "最近手头有点紧", "已经过了一周了，麻烦尽快处理"),
            stitched.transcript.messages.map { it.text },
        )
        assertTrue(stitched.unlinked.isEmpty())
    }

    @Test
    fun `选图顺序乱了也能排回来`() {
        val stitched = TranscriptStitcher.stitch(listOf(third, first, second))
        assertEquals(listOf(1, 2, 0), stitched.order)
        assertEquals("押金什么时候退呀", stitched.transcript.messages.first().text)
    }

    @Test
    fun `认错个别字或只露出半条，仍算同一条`() {
        val blurred = part(OTHER to "两天就转给你", ME to "好的，那我等你消悬", OTHER to "过两天再说")
        val stitched = TranscriptStitcher.stitch(listOf(first, blurred))
        assertEquals(listOf("押金什么时候退呀", "这两天就转给你", "好的，那我等你消息", "过两天再说"), stitched.transcript.messages.map { it.text })
    }

    @Test
    fun `接不上时标出来，不硬拼`() {
        val elsewhere = part(OTHER to "你钥匙还没还呢", ME to "昨天已经放前台了")
        assertEquals(listOf(1), TranscriptStitcher.stitch(listOf(first, elsewhere)).unlinked)
        assertEquals("只重复一句「好的」不算接上", 0, TranscriptStitcher.overlap(listOf(ChatMessage(ME, "好的")), listOf(ChatMessage(ME, "好的"))))
    }

    @Test
    fun `后一张没有时间条时沿用前一张的时间`() {
        val timed = first.copy(messages = first.messages.map { it.copy(time = captured.minusDays(2), timeInferred = true) })
        val last = TranscriptStitcher.stitch(listOf(timed, second)).transcript.messages.last()
        assertEquals(captured.minusDays(2), last.time)
        assertTrue(last.timeInferred)
    }
}
