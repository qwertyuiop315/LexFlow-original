package com.lexflow.pocket.language

import com.lexflow.pocket.model.Speaker
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ChatTextReaderTest {
    private val now = LocalDateTime.of(2026, 12, 4, 9, 0)

    @Test
    fun `昵称和时间在一行，内容在下一行`() {
        val chat = ChatTextReader.read("房东李姐 2026/12/1 14:32\n周五前把押金退你\n\n小陈 2026-12-01 14:33:05\n好的\n麻烦您了")
        assertEquals(listOf("房东李姐", "小陈"), chat.names)
        assertEquals("好的\n麻烦您了", chat.lines[1].text)
        assertEquals(LocalDateTime.of(2026, 12, 1, 14, 33, 5), chat.lines[1].time)
        val transcript = chat.transcript(me = "小陈", now)
        assertEquals("房东李姐", transcript.title)
        assertEquals(listOf(Speaker.OTHER, Speaker.ME), transcript.messages.map { it.speaker })
    }

    @Test
    fun `时间在前，或者只有昵称和冒号`() {
        val timed = ChatTextReader.read("[2026年12月1日 14:32] 李姐：周五退你\n[2026年12月1日 14:35] 我：好")
        assertEquals(listOf("周五退你", "好"), timed.lines.map { it.text })
        val named = ChatTextReader.read("李姐：周五退你\n小陈：好\n李姐：嗯\n小陈：谢谢")
        assertEquals(listOf("李姐", "小陈"), named.names)
        assertEquals(4, named.lines.size)
    }

    @Test
    fun `认不出格式时不硬拆，也不把「注意」当成人名`() {
        val chat = ChatTextReader.read("注意：押金周五退\n记得带钥匙")
        assertEquals("注意：押金周五退\n记得带钥匙", chat.lines.single().text)
        assertEquals(emptyList<String>(), chat.names)
        assertNull(chat.transcript(null, now).title)
        assertEquals("时间写错了就当正文", 1, ChatTextReader.read("李姐 2026/13/40 14:32\n你好").lines.size)
    }
}
