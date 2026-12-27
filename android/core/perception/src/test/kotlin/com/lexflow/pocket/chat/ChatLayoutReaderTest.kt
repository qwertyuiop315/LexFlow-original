package com.lexflow.pocket.chat

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.model.Box
import com.lexflow.pocket.model.Speaker.ME
import com.lexflow.pocket.model.Speaker.OTHER
import com.lexflow.pocket.model.Speaker.SYSTEM
import com.lexflow.pocket.ocr.TextLine
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 直接画出底色和气泡，再摆上文字行，不需要字体和模型。 */
private class Screen(val width: Int = 1080, val height: Int = 2000, val page: Int = rgb(0xEDEDED)) {
    private val pixels = IntArray(width * height) { page }
    val lines = mutableListOf<TextLine>()

    fun fill(box: Box, color: Int) = apply {
        for (y in box.top until box.bottom) pixels.fill(color, y * width + box.left, y * width + box.right)
    }

    fun text(value: String, left: Int, top: Int, right: Int = left + value.length * 46, height: Int = 46) = apply {
        lines += TextLine(value, Box(left, top, right, top + height), 0.99f)
    }

    fun centred(value: String, top: Int, height: Int = 36) = text(value, width / 2 - value.length * 18, top, width / 2 + value.length * 18, height)

    /** 画一个气泡，每行文字高 46、行距 66、内边距 36。 */
    fun bubble(left: Int, right: Int, top: Int, color: Int, vararg texts: String) = apply {
        fill(Box(left, top, right, top + 72 + texts.size * 66), color)
        texts.forEachIndexed { index, value -> text(value, left + 36, top + 46 + index * 66) }
    }

    fun read(capturedAt: LocalDateTime = LocalDateTime.of(2026, 12, 3, 21, 40)) =
        ChatLayoutReader().read(RgbImage(width, height, pixels), lines, capturedAt)
}

private fun rgb(value: Int) = 0xFF000000.toInt() or value

private val WHITE = rgb(0xFFFFFF)
private val GREEN = rgb(0x95EC69)

class ChatLayoutReaderTest {
    @Test
    fun `分清谁说的，并把折行接起来`() {
        val transcript =
            Screen()
                .text("21:40", 60, 20).text("房东李姐", 450, 120)
                .centred("昨天 14:30", 300)
                .bubble(500, 920, 380, GREEN, "押金什么时候退")
                .bubble(160, 900, 560, WHITE, "这两天就转给你，你先把", "钥匙寄回来")
                .read()
        assertEquals("房东李姐", transcript.title)
        val (mine, theirs) = transcript.messages
        assertEquals(ME to "押金什么时候退", mine.speaker to mine.text)
        assertEquals(OTHER to "这两天就转给你，你先把钥匙寄回来", theirs.speaker to theirs.text)
        assertEquals(LocalDateTime.of(2026, 12, 2, 14, 30), mine.time)
        assertTrue("时间条只紧挨着第一条", !mine.timeInferred && theirs.timeInferred)
    }

    @Test
    fun `邮箱和号码折行时接得上，英文单词之间留空格，自己换行的还是换行`() {
        fun said(vararg rows: String) = Screen().bubble(60, 940, 380, WHITE, *rows).read().messages.single().text
        assertEquals("发票寄邮箱demo_541@example.com", said("发票寄邮箱demo_541@exam", "ple.com"))
        assertEquals("卡号6222 0200 0000 0000 018", said("卡号6222 0200 0000", "0000 018"))
        assertEquals("ok see you tomorrow", said("ok see you", "tomorrow"))
        assertEquals("第一\n第二条写的是违约金", said("第一", "第二条写的是违约金"))
    }

    @Test
    fun `占满整行的长消息靠同色气泡一起判断`() {
        val transcript =
            Screen()
                .bubble(160, 925, 100, WHITE, "一二三四五六七八九十一二三四五")
                .bubble(155, 920, 300, GREEN, "一二三四五六七八九十一二三四五")
                .bubble(160, 480, 500, WHITE, "知道了")
                .bubble(640, 920, 700, GREEN, "好的")
                .read()
        assertEquals(listOf(OTHER, ME, OTHER, ME), transcript.messages.map { it.speaker })
    }

    @Test
    fun `白气泡配浅灰页面也能分开`() {
        val transcript =
            Screen(page = rgb(0xF4F6F9))
                .bubble(160, 480, 100, WHITE, "收到了")
                .bubble(160, 700, 300, WHITE, "明天给你回复")
                .bubble(600, 920, 500, rgb(0xCCE3FF), "谢谢")
                .read()
        assertEquals(listOf(OTHER, OTHER, ME), transcript.messages.map { it.speaker })
    }

    @Test
    fun `群聊带上每个人的昵称`() {
        val transcript =
            Screen()
                .text("21:40", 60, 20).text("合租三人组(3)", 400, 120)
                .text("阿哲", 164, 330, height = 34).bubble(160, 560, 380, WHITE, "水电我来结")
                .text("小林", 164, 560, height = 34).bubble(160, 460, 610, WHITE, "可以")
                .read()
        assertEquals("合租三人组", transcript.title)
        assertTrue(transcript.group)
        assertEquals(listOf("阿哲", "小林"), transcript.messages.map { it.name })
    }

    @Test
    fun `合同这类两侧贴边的纸面不当成聊天`() {
        val transcript =
            Screen(page = rgb(0xD9D4CA))
                .bubble(70, 1010, 100, WHITE, "房屋租赁合同", "出租方（甲方）：李某", "押金：乙方向甲方支付押金2800元")
                .read()
        assertTrue(transcript.messages.isEmpty())
    }

    @Test
    fun `海报上压着色块的字不当成聊天`() {
        val poster = Screen(height = 1440)
        // 照片铺满到边，一行一个颜色，最多的那种也只占四分之一。
        for (row in 0 until 1440 step 90) poster.fill(Box(0, row, 1080, row + 90), if (row % 360 == 0) WHITE else rgb(0x406080 + row * 5))
        val transcript = poster.bubble(60, 700, 900, rgb(0xC03020), "我自己家也吃这一款", "高山苹果五斤装").read()
        assertTrue(transcript.messages.isEmpty())
    }

    @Test
    fun `居中的提示不算任何人说的话，输入栏不算消息`() {
        val transcript =
            Screen()
                .bubble(160, 480, 300, WHITE, "收到了")
                .centred("对方撤回了一条消息", 500)
                .fill(Box(0, 1850, 1080, 2000), rgb(0xF7F7F7))
                .fill(Box(150, 1870, 800, 1980), WHITE)
                .text("还没发出去的草稿", 180, 1900)
                .read()
        assertEquals(listOf(OTHER, SYSTEM), transcript.messages.map { it.speaker })
        assertNull(transcript.title)
    }
}
