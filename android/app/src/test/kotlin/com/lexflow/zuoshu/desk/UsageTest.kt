package com.lexflow.zuoshu.desk

import com.lexflow.zuoshu.capture.CaptureForm
import com.lexflow.zuoshu.knowledge.KnowledgePack
import com.lexflow.zuoshu.ui.trust.susScore
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** 反馈里附的数字怎么算出来的。 */
class UsageTest {
    private val pack = KnowledgePack.load { File("../../backend/app/data/everyday", it).readText() }
    private val rent = checkNotNull(pack.playbook("rent-deposit"))
    private val recognised = CaptureForm(counterpart = "房东李姐", title = "押金", playbook = rent, amountText = "2800")

    @Test
    fun `识别结果没改算认对，改过算认错，两边都没有的不计`() {
        val usage = Usage().after(recognised, recognised.copy(amountText = "2600"), seconds = 20).after(recognised, recognised, seconds = 12)
        assertEquals(2, usage.captures)
        assertEquals(mapOf("对方" to 2, "哪类事" to 2, "金额" to 1), usage.kept)
        assertEquals(mapOf("金额" to 1), usage.changed)
        assertEquals("留底 2 次，识别后没改的：对方 2/2，哪类事 2/2，金额 1/2；从打开到存下用时中位数 20 秒", usage.summary())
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
