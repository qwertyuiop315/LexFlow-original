package com.lexflow.pocket.privacy

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.model.Box
import com.lexflow.pocket.ocr.TextLine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ScreenshotMaskTest {
    private fun line(text: String, box: Box) = TextLine(text, box, 1f, FloatArray(text.length) { (it + 0.5f) / text.length })

    @Test
    fun `号码在气泡里折成两行，两半都要涂`() {
        val rows =
            listOf(
                line("打到卡上，卡号6222020", Box(200, 100, 800, 150)),
                line("000054391065，谢谢", Box(200, 170, 760, 220)),
                line("好的", Box(200, 340, 300, 390)),
            )
        val areas = ScreenshotMask.areas(rows)
        assertTrue("$areas", areas.any { it.bottom < 160 && it.left in 450..560 && it.right > 780 })
        assertTrue("$areas", areas.any { it.top > 160 && it.left < 220 && it.right in 580..700 })
        assertTrue("隔着气泡的下一条不受影响", areas.none { it.bottom > 300 })
    }

    @Test
    fun `截图只涂掉号码，不涂整行`() {
        val line = line("打13800000000", Box(100, 10, 700, 60))
        val area = ScreenshotMask.areas(listOf(line)).single()
        assertTrue("$area", area.left in 101..160 && area.right > 680)
        val image = ScreenshotMask.apply(RgbImage(800, 100, IntArray(80_000) { -1 }), listOf(line))
        assertEquals(RgbImage.OPAQUE_BLACK, image[400, 30])
        assertEquals("左边的「打」字还在", -1, image[105, 30])
    }
}
