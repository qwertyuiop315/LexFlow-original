package com.lexflow.pocket.inspect

import com.lexflow.pocket.model.Box
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LabelReaderTest {
    private fun verdict(text: String, edge: Boolean = true) = LabelReader.read(listOf(SeenText(text, edge = edge)))?.verdict

    @Test
    fun `符合国家标准的提示语都认得，识别把 I 认成 l 也不怕`() {
        listOf("AI生成", "内容由AI生成", "作者声明：内容由 AI 生成", "人工智能合成", "Al生成，请仔细甄别", "本视频由人工智能生成合成", "内容由 AI 生成，请注意辨别", "AI-generated", "Made with AI").forEach {
            assertEquals(it, Verdict.DECLARED, verdict(it))
        }
    }

    @Test
    fun `平台说疑似的，只算线索`() {
        assertEquals(Verdict.CLUES, verdict("疑似使用了AI生成技术，请谨慎甄别"))
        assertEquals("画面边上的工具水印", Verdict.CLUES, verdict("即梦AI"))
        assertNull("正文中间提到工具名不算", verdict("即梦AI", edge = false))
    }

    @Test
    fun `评论里的猜测、新闻标题和否认都不算提示`() {
        listOf("一看就是AI生成的", "这是AI生成的吗", "警惕AI合成谣言", "如何用AI生成图片", "本人实拍，非AI生成", "没有使用AI合成", "今天天气不错", "人工智能生成合成内容标识办法").forEach {
            assertNull(it, verdict(it))
        }
    }

    @Test
    fun `一段文字里，说自己是 AI 写的才算，议论别人的不算`() {
        val body = "苹果含有丰富的膳食纤维，每天吃一个，有助于肠道健康。"
        listOf("本文由 AI 生成，仅供参考。$body", "$body\n（以上内容由 AI 生成，请仔细甄别）", "$body 本回答由人工智能生成。").forEach {
            assertEquals(it, Verdict.DECLARED, LabelReader.read(it)?.verdict)
        }
        listOf(body, "他把 AI 生成的照片发到群里，说是自己拍的。$body", "本文教你怎么用 AI 生成图片，一共三步，先打开软件。").forEach {
            assertNull(it, LabelReader.read(it))
        }
    }

    @Test
    fun `说清在视频的哪几处看到、原话是什么`() {
        val lines = listOf(SeenText("AI生成", 0.0), SeenText("全场包邮", 0.0), SeenText("AI生成", 5.2), SeenText("内容由AI合成", 65.0))
        val card = LabelReader.read(lines)!!.cards.single()
        assertEquals("视频 0:00、0:05 的画面上写着「AI生成」。", card.observation)
        assertEquals(listOf("还写着「内容由AI合成」"), card.details)
    }

    @Test
    fun `录音里念出来的提示也认，说话时随口提到的不算`() {
        listOf("本音频由人工智能生成", "大家好\n以下内容由人工智能合成\n欢迎收听", "人工智能生成").forEach {
            assertEquals(it, Verdict.DECLARED, LabelReader.heard(it)?.verdict)
        }
        assertEquals("录音里说「本音频由人工智能生成」。", LabelReader.heard("本音频由人工智能生成")!!.cards.single().observation)
        listOf("现在人工智能生成的视频越来越多", "你这个是不是人工智能生成的", "我是你领导").forEach { assertNull(it, LabelReader.heard(it)) }
    }

    @Test
    fun `贴着边和角的才算在边上`() {
        assertTrue(SeenText.of("即梦AI", Box(880, 1850, 1060, 1900), 1080, 1920).edge)
        assertTrue(!SeenText.of("即梦AI", Box(400, 900, 600, 950), 1080, 1920).edge)
    }
}
