package com.lexflow.zuoshu.chat

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CaptureTimeTest {
    @Test
    fun `各家截图的文件名都能读出时间`() {
        val expected = LocalDateTime.of(2026, 12, 1, 14, 35, 22)
        listOf("Screenshot_2026-12-01-14-35-22-08_abc.jpg", "Screenshot_20261201_143522_com.tencent.mm.jpg", "IMG_20261201_143522.png").forEach {
            assertEquals(it, expected, CaptureTime.fromName(it))
        }
        assertNull(CaptureTime.fromName("mmexport1764570922000.jpg"))
        assertNull("月份不对的不算", CaptureTime.fromName("20261301143522"))
    }
}
