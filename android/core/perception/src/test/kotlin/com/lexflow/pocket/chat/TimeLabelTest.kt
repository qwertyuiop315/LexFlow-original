package com.lexflow.pocket.chat

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TimeLabelTest {
    /** 2026 年 12 月 3 日，星期四，21:40 截图。 */
    private val captured = LocalDateTime.of(2026, 12, 3, 21, 40)

    @Test
    fun `按截图时间换算各种写法`() {
        val expected =
            mapOf(
                "14:23" to "2026-12-03T14:23", "昨天 14:23" to "2026-12-02T14:23", "昨天14：23" to "2026-12-02T14:23",
                "星期二 20:11" to "2026-12-01T20:11", "周四 09:05" to "2026-11-26T09:05", "12月1日 下午2:30" to "2026-12-01T14:30",
                "12月31日 上午9:00" to "2025-12-31T09:00", "2026年11月20日 8:05" to "2026-11-20T08:05", "2026/11/20 18:05" to "2026-11-20T18:05",
                "晚上8:15" to "2026-12-03T20:15", "凌晨12:10" to "2026-12-03T00:10", "中午12:30" to "2026-12-03T12:30",
                "前天 7:01" to "2026-12-01T07:01", "11-28 16:40" to "2026-11-28T16:40", "2:30 PM" to "2026-12-03T14:30",
                "5分钟前" to "2026-12-03T21:35", "刚刚" to "2026-12-03T21:40",
            )
        expected.forEach { (label, time) -> assertEquals(label, LocalDateTime.parse(time), TimeLabel.parse(label, captured)) }
    }

    @Test
    fun `不是时间条的文字不认`() {
        listOf("你撤回了一条消息", "房东李姐", "比分3:2", "25:61", "以上是打招呼的内容").forEach { assertNull(it, TimeLabel.parse(it, captured)) }
    }
}
