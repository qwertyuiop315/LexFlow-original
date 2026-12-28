package com.lexflow.pocket.privacy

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
}
