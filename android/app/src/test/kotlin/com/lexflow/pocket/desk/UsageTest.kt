package com.lexflow.pocket.desk

import com.lexflow.pocket.ui.trust.susScore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** 反馈里附的数字怎么算出来的。 */
class UsageTest {
    @Test
    fun `用户没改的才算猜对，用时取中位数`() {
        val usage = Usage().checked(3).checked(9).checked(4).guess(Usage.SITUATION, true).guess(Usage.SITUATION, false).guess(Usage.STANCE, true)
        assertEquals("看过 3 次内容，出结果用时中位数 4 秒；替你猜的、你没改的：处境 1/2，回话的意思 1/1", usage.summary())
        assertEquals("还没有记录", Usage().summary())
    }

    @Test
    fun `可用性量表按标准算法折成百分制，没答完不给分`() {
        val best = (0..9).associateWith { if (it % 2 == 0) 5 else 1 }
        assertEquals(100.0, susScore(best)!!, 0.0)
        assertEquals(0.0, susScore(best.mapValues { 6 - it.value })!!, 0.0)
        assertEquals(50.0, susScore((0..9).associateWith { 3 })!!, 0.0)
        assertNull(susScore(best - 9))
    }
}
