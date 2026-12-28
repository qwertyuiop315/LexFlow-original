package com.lexflow.pocket

import com.lexflow.pocket.model.Box
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.TextSpan
import java.math.BigDecimal
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class ValuesTest {
    @Test
    fun `金额按分保存，显示时去掉多余的零`() {
        assertEquals("2800 元", Money.yuan(2800).toString())
        assertEquals("99.5 元", Money.yuan(BigDecimal("99.50")).toString())
        assertEquals("0.01 元", Money(1).toString())
        assertEquals(Money.yuan(300), Money.yuan(2800) - Money.yuan(2500))
        assertThrows(ArithmeticException::class.java) { Money.yuan(BigDecimal("0.001")) }
    }

    @Test
    fun `文字位置判断重叠时右端不算在内`() {
        assertTrue(TextSpan(0, 3).overlaps(TextSpan(2, 5)))
        assertFalse(TextSpan(0, 3).overlaps(TextSpan(3, 5)))
        assertThrows(IllegalArgumentException::class.java) { TextSpan(4, 2) }
    }

    @Test
    fun `多个区域合并成外接矩形`() {
        val box = Box.around(listOf(Box(10, 20, 30, 40), Box(5, 25, 20, 60)))
        assertEquals(Box(5, 20, 30, 60), box)
        assertEquals(17, box.centerX)
    }
}
