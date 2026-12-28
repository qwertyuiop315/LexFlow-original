package com.lexflow.pocket.ocr

import com.lexflow.pocket.chat.ReadScreen
import com.lexflow.pocket.chat.ReadScreens
import com.lexflow.pocket.chat.Stitched
import com.lexflow.pocket.model.Box
import com.lexflow.pocket.model.ChatMessage
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.Transcript
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ParagraphsTest {
    private val now = LocalDateTime.of(2026, 12, 3, 21, 40)

    private fun line(text: String, left: Int, top: Int, size: Int = 40) = TextLine(text, Box(left, top, left + text.length * size, top + size), 0.99f)

    private fun screens(lines: List<TextLine>, vararg messages: ChatMessage) =
        ReadScreens(listOf(ReadScreen(lines, "")), Stitched(Transcript(null, messages.toList(), now), listOf(0), emptyList()))

    @Test
    fun `写到头折下来的行接成一段，没写到头的另起一段`() {
        val notice =
            listOf(
                line("您的账户涉嫌异常交易，请您在今天之内", 60, 100),
                line("把钱转到安全账户", 60, 160),
                line("详情点开链接", 60, 220),
            )
        assertEquals(listOf("您的账户涉嫌异常交易，请您在今天之内把钱转到安全账户", "详情点开链接"), Paragraphs.of(notice))
    }

    @Test
    fun `字号不同、隔得远、没对齐的不接`() {
        val poster = listOf(line("我自己家也吃这一款", 60, 100, 90), line("高山苹果五斤装第二件半价", 60, 220, 48), line("示例鲜果旗舰店", 60, 420, 48), line("另一栏", 600, 480, 48))
        assertEquals(poster.map { it.text }, Paragraphs.of(poster))
        assertTrue(Paragraphs.of(emptyList()).isEmpty())
    }

    @Test
    fun `聊天按消息分段，自己说的话不算别人说的`() {
        val chat = screens(emptyList(), ChatMessage(Speaker.SYSTEM, "15:36"), ChatMessage(Speaker.OTHER, "你先转8000到这张卡上"), ChatMessage(Speaker.ME, "我转给你"))
        assertTrue(chat.isChat)
        assertEquals("你先转8000到这张卡上\n我转给你", chat.text)
        assertEquals("你先转8000到这张卡上", chat.told)
        val page = screens(listOf(line("一段说明", 60, 100)))
        assertFalse(page.isChat)
        assertEquals("一段说明" to "一段说明", page.text to page.told)
    }
}
