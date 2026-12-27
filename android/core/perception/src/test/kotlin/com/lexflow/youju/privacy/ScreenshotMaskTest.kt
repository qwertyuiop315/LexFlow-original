package com.lexflow.youju.privacy

import com.lexflow.youju.image.RgbImage
import com.lexflow.youju.model.Box
import com.lexflow.youju.ocr.TextLine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ScreenshotMaskTest {
    @Test
    fun `截图只涂掉号码，不涂整行`() {
        val text = "打13800000000"
        val positions = FloatArray(text.length) { (it + 0.5f) / text.length }
        val line = TextLine(text, Box(100, 10, 700, 60), 1f, positions)
        val area = ScreenshotMask.areas(listOf(line)).single()
        assertTrue("$area", area.left in 101..160 && area.right > 680)
        val image = ScreenshotMask.apply(RgbImage(800, 100, IntArray(80_000) { -1 }), listOf(line))
        assertEquals(RgbImage.OPAQUE_BLACK, image[400, 30])
        assertEquals("左边的「打」字还在", -1, image[105, 30])
    }
}
