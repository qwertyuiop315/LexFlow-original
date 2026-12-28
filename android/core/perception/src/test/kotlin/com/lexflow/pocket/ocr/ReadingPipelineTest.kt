package com.lexflow.pocket.ocr

import com.lexflow.pocket.image.RgbImage
import java.nio.FloatBuffer
import kotlin.math.abs
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

private const val WHITE = -1
private val BLACK = RgbImage.OPAQUE_BLACK

private class FakeModel(private val characters: String? = null, private val answer: (LongArray) -> Tensor) : TensorModel {
    val shapes = mutableListOf<List<Long>>()
    override val inputs = emptyMap<String, LongArray>()

    override fun run(input: FloatBuffer, shape: LongArray): Tensor = answer(shape.also { shapes += it.toList() })

    override fun run(inputs: Map<String, Tensor>): List<Tensor> = error("文字识别的模型只有一个输入")

    override fun metadata(key: String): String? = characters

    override fun close() = Unit
}

class ReadingPipelineTest {
    @Test
    fun `最小外接矩形认得倾斜的块`() {
        val corners = listOf(Point(0f, 0f), Point(100f, 10f), Point(98f, 30f), Point(-2f, 20f), Point(50f, 12f))
        val rect = minimumAreaRect(convexHull(corners))
        assertEquals(100.5f, rect.width, 0.6f)
        assertEquals(20.1f, rect.height, 0.6f)
        assertEquals(0.0997f, rect.angle, 0.01f)
    }

    @Test
    fun `概率图里的两行字分成两块并外扩`() {
        val width = 200
        val values = FloatArray(width * 100)
        for (y in 10 until 20) for (x in 20 until 120) values[y * width + x] = 0.9f
        for (y in 50 until 60) for (x in 20 until 60) values[y * width + x] = 0.9f
        for (y in 80 until 90) for (x in 20 until 60) values[y * width + x] = 0.35f
        val regions = ProbabilityMap(values, width, 100).regions(DetectorConfig())
        assertEquals("把握不够的那块不要", 2, regions.size)
        val first = regions.minBy { it.rect.centerY }.rect
        assertTrue("$first", first.width > 110 && first.height > 20 && abs(first.angle) < 0.01f)
    }

    @Test
    fun `解码时去掉空白和连续重复，并记下每个字的位置`() {
        // 字表：0 空白，1 退，2 你，3 空格。每步的最可能类别依次为 1 1 0 1 2 0 0 0。
        val best = intArrayOf(1, 1, 0, 1, 2, 0, 0, 0)
        val model =
            FakeModel("退\n你") { shape ->
                val data = FloatArray(8 * 4)
                best.forEachIndexed { step, index -> data[step * 4 + index] = 0.8f }
                assertEquals(listOf(1L, 3L, 48L, 320L), shape.toList())
                Tensor(longArrayOf(1, 8, 4), data)
            }
        val image = RgbImage(400, 60, IntArray(24_000) { WHITE })
        val result = TextRecognizer(model).recognize(image, listOf(RotatedRect(200f, 30f, 320f, 48f, 0f))).single()
        assertEquals("退退你", result.text)
        assertEquals(0.8f, result.confidence, 0.001f)
        assertArrayEquals(floatArrayOf(0.5f / 8, 3.5f / 8, 4.5f / 8), result.positions, 0.001f)
    }

    @Test
    fun `长截图切成有重叠的几块`() {
        val model = FakeModel { shape -> Tensor(longArrayOf(1, 1, shape[2], shape[3]), FloatArray((shape[2] * shape[3]).toInt())) }
        TextDetector(model).detect(RgbImage(540, 5400, IntArray(540 * 5400) { WHITE }))
        assertTrue("${model.shapes}", model.shapes.size in 4..6)
        assertTrue("每块宽高都是 32 的倍数", model.shapes.all { it[2] % 32 == 0L && it[3] % 32 == 0L })
    }

    @Test
    fun `补回漏掉的行尾，但不越过边框和头像`() {
        val image = canvas(900, 100)
        image.ink(100..140, 30..60).ink(160..200, 30..60).ink(230..245, 35..55) // 检测只框到前两个字
        image.ink(330..899, 0..99) // 气泡外的另一种底色
        val rect = RowCompleter(image).complete(listOf(RotatedRect(150f, 45f, 104f, 40f, 0f))).single()
        val bounds = rect.bounds()
        assertTrue("$bounds", bounds.right in 246..260 && bounds.left in 90..100)
    }

    @Test
    fun `先补全行尾再识别，没把握的整行不要`() {
        val image = canvas(736, 736)
        image.ink(100..140, 106..124).ink(160..198, 106..124).ink(210..222, 110..120) // 最后一笔检测没框到
        image.ink(100..140, 306..324)
        val detection =
            FakeModel { shape ->
                val width = shape[3].toInt()
                val data = FloatArray(width * shape[2].toInt())
                for (y in 110 until 120) for (x in 108 until 192) data[y * width + x] = 0.9f
                for (y in 310 until 320) for (x in 108 until 132) data[y * width + x] = 0.9f
                Tensor(longArrayOf(1, 1, shape[2], shape[3]), data)
            }
        // 窄的那行先送进去，认成「退」，把握只有 0.4；宽的认成「你」，把握 0.9。
        val recognition = FakeModel("退\n你") { Tensor(longArrayOf(2, 1, 4), floatArrayOf(0f, 0.4f, 0f, 0f, 0f, 0f, 0.9f, 0f)) }
        val line = OnDeviceTextReader(TextDetector(detection), TextRecognizer(recognition)).read(image).single()
        assertEquals("你", line.text)
        assertTrue("${line.box}", line.box.right in 223..230)
    }

    @Test
    fun `看得出来的误认会改过来，长度不变`() {
        val cases =
            mapOf(
                "原物?5465.00" to "原物¥5465.00", "五百—十八条" to "五百一十八条", "（—）押金" to "（一）押金", "5.858元" to "5,858元",
                "你确定吗?" to "你确定吗?", "2026-12-01" to "2026-12-01", "单号20O6l8" to "单号200618", "demo@example.c0m，谢谢" to "demo@example.com，谢谢",
            )
        cases.forEach { (wrong, right) ->
            assertEquals(right, MisreadFixes.apply(wrong))
            assertEquals(wrong.length, MisreadFixes.apply(wrong).length)
        }
    }

    private fun canvas(width: Int, height: Int) = RgbImage(width, height, IntArray(width * height) { WHITE })

    private fun RgbImage.ink(columns: IntRange, rows: IntRange) = apply { for (y in rows) for (x in columns) pixels[y * width + x] = BLACK }
}
