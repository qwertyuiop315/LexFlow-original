package com.lexflow.pocket.language

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AmountParserTest {
    private fun yuan(text: String): List<String> =
        AmountParser.parse(text).map { it.money.toString().removeSuffix(" 元") }

    @Test
    fun `中文数字按口语习惯换算`() {
        val expected =
            mapOf(
                "两千八" to 2800L, "一千五" to 1500L, "一百二" to 120L, "一百零二" to 102L, "三万五" to 35000L,
                "两万三千" to 23000L, "十五" to 15L, "二十" to 20L, "一千零五十" to 1050L, "五百二十" to 520L,
                "二八〇〇" to 2800L, "一万" to 10000L, "十" to 10L,
            )
        expected.forEach { (text, value) -> assertEquals(text, value, ChineseNumber.parse(text)) }
        assertEquals(null, ChineseNumber.parse("两千块"))
        assertEquals(null, ChineseNumber.parse("万五"))
    }

    @Test
    fun `带货币单位的金额`() {
        assertEquals(listOf("2800"), yuan("押金是2800元"))
        assertEquals(listOf("2800"), yuan("一共两千八百块"))
        assertEquals(listOf("99.9"), yuan("就退你99.9块钱"))
        assertEquals(listOf("12500"), yuan("合计￥12,500"))
        assertEquals(listOf("300", "2500"), yuan("扣300块保洁费，退2500元"))
        assertEquals(listOf("25000"), yuan("2万5"))
        assertEquals(listOf("2800"), yuan("2.8k 今晚转"))
        assertEquals(listOf("15000"), yuan("学费1.5w"))
    }

    @Test
    fun `没有单位时要看前后文`() {
        assertEquals(listOf("2800"), yuan("我把2800退给你"))
        assertEquals(listOf("1500"), yuan("还欠我一千五"))
        assertEquals(listOf("640"), yuan("工资640什么时候发"))
    }

    @Test
    fun `不是金额的数字不认`() {
        listOf(
            "住了3年了", "302室", "2026年12月1号搬走的", "打我电话13800000000", "下午14:30见", "7天内", "第12次了",
            "订单号20261201123456", "一共3个人", "百分之二十", "12月31日前", "5G信号不好", "离学校3km", "千万别忘了",
        ).forEach { assertTrue("$it → ${yuan(it)}", yuan(it).isEmpty()) }
    }

    @Test
    fun `约数要标出来`() {
        assertTrue(AmountParser.parse("大概两千块").single().approximate)
        assertTrue(AmountParser.parse("三百多块").single().approximate)
        assertTrue(!AmountParser.parse("整整三百块").single().approximate)
    }
}
