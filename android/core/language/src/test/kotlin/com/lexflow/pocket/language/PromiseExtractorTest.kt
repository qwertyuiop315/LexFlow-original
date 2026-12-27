package com.lexflow.pocket.language

import com.lexflow.pocket.model.ChatMessage
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.Speaker.ME
import com.lexflow.pocket.model.Speaker.OTHER
import com.lexflow.pocket.model.Transcript
import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PromiseExtractorTest {
    private val start = LocalDateTime.of(2026, 12, 1, 14, 0)

    private fun chat(vararg lines: Pair<Speaker, String>) =
        Transcript(
            title = "房东李姐",
            messages = lines.mapIndexed { i, (speaker, text) -> ChatMessage(speaker, text, time = start.plusMinutes(i.toLong())) },
            capturedAt = start.plusHours(1),
        )

    private fun promises(vararg lines: Pair<Speaker, String>, subject: String? = null) =
        PromiseExtractor().read(chat(*lines), subject).promises

    @Test
    fun `一句话里的事项、金额和日期`() {
        val promise = promises(ME to "押金什么时候退呀", OTHER to "周五前把2800押金退你").single()
        assertEquals("退押金", promise.what)
        assertEquals(Money.yuan(2800), promise.amount)
        assertEquals(LocalDate.of(2026, 12, 4), promise.due?.date)
        assertEquals(OTHER, promise.by)
        assertEquals("周五前把2800押金退你", promise.quote)
    }

    @Test
    fun `一句话拆成几条发时，从旁边补全`() {
        val found = promises(ME to "李姐 押金的事", OTHER to "知道知道", OTHER to "转你", OTHER to "这周五吧")
        assertEquals(1, found.map { it.due?.date }.distinct().size)
        assertEquals(LocalDate.of(2026, 12, 4), found.first().due?.date)
        assertEquals("付押金", found.first { "转" in it.quote }.what)
    }

    @Test
    fun `扣款金额不当成要给的钱`() {
        val promise = promises(OTHER to "扣300保洁费，剩下2500明天退你").single()
        assertTrue(promise.partial)
        assertEquals(Money.yuan(2500), promise.amount)
        assertEquals(null, promises(OTHER to "要扣300块保洁费").single().amount)
    }

    @Test
    fun `对方同意你提出的时间，也算答应，但写明是推出来的`() {
        val promise = promises(ME to "那麻烦周五之前转给我", OTHER to "可以", subject = "工资").single()
        assertEquals(LocalDate.of(2026, 12, 4), promise.due?.date)
        assertEquals("付工资", promise.what)
        assertTrue(promise.reasons.single().contains("对方回「可以」"))
    }

    @Test
    fun `带前提的承诺留下前提`() {
        val promise = promises(OTHER to "你把钥匙寄回来我就退你押金").single()
        assertEquals("你把钥匙寄回来", promise.condition)
        assertEquals(null, promise.due)
    }

    @Test
    fun `没有承诺的聊天不误报`() {
        assertTrue(
            promises(
                ME to "在吗", OTHER to "在的", ME to "宽带密码是多少", OTHER to "贴在路由器背面", ME to "好的谢谢",
                OTHER to "再等等吧，最近手头紧", OTHER to "押金不退的", ME to "我12月1号搬走的",
            ).isEmpty(),
        )
    }

    @Test
    fun `对方说已经转了时给出提示`() {
        val reading = PromiseExtractor().read(chat(ME to "转了吗", OTHER to "已经转给你了，查收一下"))
        assertEquals(listOf(1), reading.settledHints)
        assertTrue(reading.promises.isEmpty())
    }
}
