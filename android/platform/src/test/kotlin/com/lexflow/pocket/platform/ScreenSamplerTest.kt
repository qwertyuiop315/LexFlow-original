package com.lexflow.pocket.platform

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.platform.inspect.ScreenSampler
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 取样时怎么认出黑屏和静止的画面。 */
class ScreenSamplerTest {
    /** 上面一条状态栏，下面一整片同样的颜色。 */
    private fun screen(color: Int) = RgbImage(90, 200, IntArray(90 * 200) { if (it < 90 * 8) 0xFFFFFF else color })

    @Test
    fun `不许截屏的应用取到的是黑的，深色界面不算`() {
        assertTrue(ScreenSampler.dark(screen(0x000000)))
        assertTrue(ScreenSampler.dark(screen(0x050505)))
        assertFalse(ScreenSampler.dark(screen(0x181818)))
    }

    @Test
    fun `只有状态栏上的时间变了，算静止的画面`() {
        val later = screen(0x808080).also { screen -> repeat(8) { row -> screen.pixels.fill(0x000000, row * 90, row * 90 + 14) } }
        assertFalse(ScreenSampler.differs(screen(0x808080), later))
        assertTrue(ScreenSampler.differs(screen(0x808080), screen(0x20C020)))
    }
}
