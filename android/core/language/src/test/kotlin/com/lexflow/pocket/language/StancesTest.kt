package com.lexflow.pocket.language

import com.lexflow.pocket.model.Stance
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class StancesTest {
    @Test
    fun `平台、商家和发布者常见的回复都认得出态度`() {
        val expected =
            mapOf(
                "您举报的视频已下架" to Stance.DONE,
                "已经删了，不好意思" to Stance.DONE,
                "我们会尽快删除该内容" to Stance.AGREE,
                "最多给您退一半" to Stance.PARTIAL,
                "请您提供权属证明和身份证明" to Stance.ASK_MORE,
                "正在核实中，请耐心等待" to Stance.DELAY,
                "经核实未发现违规" to Stance.DENY,
                "这是本人实拍，不是 AI" to Stance.DENY,
                "不会删的，你尽管去告" to Stance.REFUSE,
                "您的投诉不予受理" to Stance.REFUSE,
                "您好，在的" to Stance.INFORM,
            )
        check(expected)
    }

    @Test
    fun `一半答应一半不答应的，算只处理一部分，不当成拒绝也不当成让你等`() {
        val expected =
            mapOf(
                "您好，直播间那条先帮您下架，别的过几天再说，赔偿我们不考虑" to Stance.PARTIAL,
                "只删这条，不赔" to Stance.PARTIAL,
                "已经删了一条，其他的不删" to Stance.PARTIAL,
                "不赔钱，最多把视频删了" to Stance.PARTIAL,
                "赔偿我们不考虑" to Stance.REFUSE,
                "只有本人投诉才能处理，其他人不受理" to Stance.REFUSE,
                "已经处理了，其他问题请联系客服" to Stance.DONE,
                "您反馈的内容已处理中，请耐心等待" to Stance.DELAY,
                "马上处理您这条，其他的也会处理" to Stance.AGREE,
                "先提交材料，我们三个工作日内处理" to Stance.DELAY,
            )
        check(expected)
    }

    @Test
    fun `几种态度都沾边时把握更低，并说得出看到了什么`() {
        val clear = StanceCues.judge("您的投诉不予受理")
        val mixed = StanceCues.judge("您的投诉不予受理，如需继续请您补充材料")
        assertTrue("${mixed.confidence} < ${clear.confidence}", mixed.confidence < clear.confidence)
        assertEquals(listOf("明确说了不办"), clear.reasons)
    }

    private fun check(expected: Map<String, Stance>) =
        expected.forEach { (text, stance) -> assertEquals("$text → ${StanceCues.judge(text).reasons}", stance, StanceCues.judge(text).stance) }
}
