package com.lexflow.youju.privacy

import com.lexflow.youju.image.RgbImage
import com.lexflow.youju.model.Box
import com.lexflow.youju.ocr.TextLine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AliasBookTest {
    @Test
    fun `占位符能原样换回来，前后一致`() {
        val book = AliasBook()
        val masked = book.mask("李姐，我是陈默，电话13800000000", names = listOf("陈默", "李姐"))
        assertEquals("【自然人_001】，我是【自然人_002】，电话【手机号_001】", masked)
        assertEquals("请李姐联系13800000000", book.restore("请【自然人_001】联系【手机号_001】"))
        assertEquals("再次出现时用同一个占位符", "【手机号_001】", book.mask("13800000000"))
        assertEquals("不认识的占位符不乱猜", "【手机号_009】", book.restore("【手机号_009】"))
    }

    @Test
    fun `地址能找出来，金额日期不受影响`() {
        val kinds = { text: String -> SensitiveScanner.scan(text).map { it.kind to it.value } }
        assertEquals(listOf(SensitiveKind.ADDRESS to "南山区幸福路12号3栋502室"), kinds("我住南山区幸福路12号3栋502室"))
        assertTrue(kinds("押金2800元，12月15日前退").isEmpty())
        assertTrue(kinds("走了一路都没看到").isEmpty())
    }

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
