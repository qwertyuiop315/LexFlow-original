package com.lexflow.pocket.matter

import com.lexflow.pocket.model.TextSpan
import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

class ConfirmationGateTest {
    private var now = Instant.ofEpochSecond(1_800_000_000)
    private val gate = ConfirmationGate { now }
    private val message = ExternalAction.SendText("你好，这条视频用了我的样子", "微信")

    @Test
    fun `凭证限时，而且只能用一次`() {
        val approval = gate.approve(gate.preview(message))!!
        assertEquals(message, gate.redeem(approval))
        assertNull("同一次确认不能发两回", gate.redeem(approval))
        val stale = gate.approve(gate.preview(message))!!
        now = now.plusSeconds(600)
        assertNull("过了 5 分钟要重新确认", gate.redeem(stale))
    }

    @Test
    fun `放行的就是预览过的那一份`() {
        val preview = gate.preview(message)
        val approval = gate.approve(preview)!!
        assertSame(preview.action, approval.action)
        assertEquals(preview.digest, approval.digest)
    }

    @Test
    fun `有必须改的问题时不能继续`() {
        val issue = Issue(TextSpan(0, 2), Severity.MUST_FIX, "法规库里查不到")
        val preview = gate.preview(message, listOf(issue))
        assertEquals(listOf("法规库里查不到"), preview.blockers)
        assertNull(gate.approve(preview))
    }

    @Test
    fun `带哪些原文件也算在确认的内容里`() {
        val handoff = ExternalAction.HandOff("材料", "{}", "电脑", files = listOf("v1"))
        assertNotEquals(gate.preview(handoff).digest, gate.preview(handoff.copy(files = listOf("v1", "v2"))).digest)
    }

    @Test
    fun `交给云端或电脑的内容露出号码会被拦下，自己发消息只提醒`() {
        val text = "我的电话 13800000000"
        assertTrue(gate.preview(ExternalAction.AskCloud(text, "云端")).blockers.isNotEmpty())
        assertTrue(gate.preview(ExternalAction.HandOff(text, text, "电脑")).blockers.isNotEmpty())
        val own = gate.preview(ExternalAction.SendText(text, "微信"))
        assertTrue(own.blockers.isEmpty() && own.warnings.isNotEmpty())
        assertNotNull(gate.approve(own))
    }
}
