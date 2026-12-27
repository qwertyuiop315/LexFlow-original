package com.lexflow.zuoshu.language

import com.lexflow.zuoshu.model.Certainty
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DueDateParserTest {
    /** 2026 年 12 月 1 日，星期二。 */
    private val tuesday = LocalDate.of(2026, 12, 1)

    private fun due(text: String, saidOn: LocalDate = tuesday): String? =
        DueDateParser.parse(text, saidOn).firstOrNull { it.due != null }?.due?.date?.toString()

    @Test
    fun `按说话那天换算口语时间`() {
        val expected =
            mapOf(
                "今晚转你" to "2026-12-01", "马上退" to "2026-12-01", "明天给你" to "2026-12-02", "后天吧" to "2026-12-03",
                "大后天" to "2026-12-04", "这两天就转" to "2026-12-03", "过两天给你" to "2026-12-04", "过几天再说" to "2026-12-04",
                "3天内退" to "2026-12-04", "三天之内" to "2026-12-04", "48小时内到账" to "2026-12-03", "24小时内处理" to "2026-12-02",
                "3-5个工作日退回" to "2026-12-08", "7个工作日内" to "2026-12-10", "一周内" to "2026-12-08", "两个星期内" to "2026-12-15",
                "半个月内" to "2026-12-16", "一个月内" to "2027-01-01", "两三天内" to "2026-12-04", "三五天之内" to "2026-12-06",
                "一周后" to "2026-12-08", "这周内" to "2026-12-06", "这个月内" to "2026-12-31", "二十天内" to "2026-12-21",
            )
        expected.forEach { (text, date) -> assertEquals(text, date, due(text)) }
    }

    @Test
    fun `星期几按一周从周一开始算`() {
        val expected =
            mapOf(
                "周五前转你" to "2026-12-04", "星期五" to "2026-12-04", "这周五" to "2026-12-04", "周一吧" to "2026-12-07",
                "下周三" to "2026-12-09", "下个星期一" to "2026-12-07", "下下周二" to "2026-12-15", "下周" to "2026-12-13",
                "周末给你" to "2026-12-06", "下周末" to "2026-12-13", "礼拜天" to "2026-12-06", "周二" to "2026-12-01",
            )
        expected.forEach { (text, date) -> assertEquals(text, date, due(text)) }
        assertEquals("周日说的「下周一」是第二天", "2026-12-07", due("下周一", LocalDate.of(2026, 12, 6)))
    }

    @Test
    fun `几号和月份`() {
        val expected =
            mapOf(
                "15号之前" to "2026-12-15", "15号" to "2026-12-15", "下个月15号" to "2027-01-15", "下月初" to "2027-01-05",
                "月底前" to "2026-12-31", "下个月底" to "2027-01-31", "下个月" to "2027-01-31", "月中" to "2026-12-15",
                "12月31日前" to "2026-12-31", "1月5号" to "2027-01-05", "12.20之前" to "2026-12-20", "2027年1月8日" to "2027-01-08",
                "十二月二十号" to "2026-12-20", "年底前" to "2026-12-31", "元旦前" to "2026-12-31", "过年前" to "2027-02-05",
            )
        expected.forEach { (text, date) -> assertEquals(text, date, due(text)) }
        assertEquals("20 号说「15 号」指下个月", "2027-01-15", due("15号给你", LocalDate.of(2026, 12, 20)))
        assertEquals("过去的日期也如实换算", "2026-11-20", due("我11月20号搬走的"))
    }

    @Test
    fun `换算不出日期时不硬猜`() {
        listOf("尽快给你", "回头转你", "有空就弄", "到时候再说", "退租后7天内退还", "收到货后3天内退款", "发工资那天给你", "年后再说").forEach {
            assertNull(it, due(it))
            assertTrue(it, DueDateParser.parse(it, tuesday).isNotEmpty())
        }
    }

    @Test
    fun `不是日期的数字不认`() {
        listOf("302号楼", "3号线", "门牌8号院", "2800块", "13800000000", "住了三年").forEach {
            assertNull(it, due(it))
        }
    }

    @Test
    fun `含糊说法标成约数并说明怎么算的`() {
        val rough = DueDateParser.parse("过两天", tuesday).single().due!!
        assertEquals(Certainty.APPROXIMATE, rough.certainty)
        assertEquals("「过两天」按 3 天后算", rough.explanation)
        assertEquals(Certainty.EXACT, DueDateParser.parse("月底前", tuesday).single().due!!.certainty)
    }
}
