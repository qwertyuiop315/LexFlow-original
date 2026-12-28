package com.lexflow.pocket.inspect.model

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RecorderTest {
    private fun tone(hertz: Int, rate: Int) = FloatArray(rate) { sin(2 * PI * hertz * it / rate).toFloat() }

    private fun record(samples: FloatArray, rate: Int) = Recorder(rate).apply { samples.forEach(::add) }.finish(whole = true).samples

    @Test
    fun `各种采样率换成 16 千赫，音高、响度和时间都不变`() {
        val expected = tone(1000, 16_000)
        listOf(8_000, 11_025, 16_000, 22_050, 44_100, 48_000).forEach { rate ->
            val actual = record(tone(1000, rate), rate)
            assertEquals("$rate", 16_000, actual.size)
            // 开头和结尾缺一半的输入，不比。
            (100 until 15_900).forEach { assertEquals("$rate 第 $it 个", expected[it], actual[it], 2e-3f) }
        }
    }

    @Test
    fun `装不下的高音会滤掉，不会折回来变成杂音`() {
        val rest = record(tone(10_000, 48_000), 48_000).drop(100).dropLast(100)
        assertTrue("最大 ${rest.maxOf(::abs)}", rest.all { abs(it) < 1e-3f })
    }

    @Test
    fun `攒够五分钟就停，不再占内存`() {
        val recorder = Recorder(8_000)
        repeat(299 * 8_000) { recorder.add(0.1f) }
        assertFalse(recorder.full)
        repeat(2 * 8_000) { recorder.add(0.1f) }
        assertTrue(recorder.full)
        assertEquals(300.0, recorder.finish(whole = false).seconds, 0.0)
    }
}
