package com.lexflow.pocket.ocr

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.image.blue
import com.lexflow.pocket.image.green
import com.lexflow.pocket.image.red
import java.nio.FloatBuffer
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/** 一行文字的识别结果。[positions] 是每个字在行内的横向位置（0 到 1），打码时按它找到要涂的部分。 */
class RecognizedText(val text: String, val confidence: Float, val positions: FloatArray)

/** 把一行文字的图像读成字。模型为 PP-OCRv4 识别模型，字表存在模型的元数据里。 */
class TextRecognizer(private val model: TensorModel) {
    private val characters: List<String> =
        listOf("") + requireNotNull(model.metadata("character")) { "识别模型里没有字表" }.split("\n") + " "

    fun recognize(image: RgbImage, regions: List<RotatedRect>): List<RecognizedText> {
        val results = arrayOfNulls<RecognizedText>(regions.size)
        // 宽度相近的放在一批，减少补白带来的无效计算。
        regions.indices.sortedBy { targetWidth(regions[it]) }.chunked(BATCH).forEach { batch ->
            val width = max(MIN_WIDTH, batch.maxOf { targetWidth(regions[it]) })
            val input = directFloats(batch.size * 3 * HEIGHT * width)
            batch.forEachIndexed { slot, index ->
                writeLine(image, regions[index], input, slot * 3 * HEIGHT * width, width)
            }
            val output = model.run(input, longArrayOf(batch.size.toLong(), 3, HEIGHT.toLong(), width.toLong()))
            batch.forEachIndexed { slot, index ->
                results[index] = decode(output, slot, usedShare = targetWidth(regions[index]).toFloat() / width)
            }
        }
        return results.map(::checkNotNull)
    }

    private fun targetWidth(rect: RotatedRect): Int {
        val (along, across) = readingSize(rect)
        return ceil(HEIGHT * along / max(1f, across)).toInt().coerceIn(1, MAX_WIDTH)
    }

    /** 很窄很高的块按竖排文字处理。 */
    private fun isVertical(rect: RotatedRect): Boolean = rect.height > VERTICAL_RATIO * rect.width

    private fun readingSize(rect: RotatedRect): Pair<Float, Float> =
        if (isVertical(rect)) rect.height to rect.width else rect.width to rect.height

    /** 沿文字方向直接从原图取样，省去先裁剪再旋转再缩放。 */
    private fun writeLine(image: RgbImage, rect: RotatedRect, out: FloatBuffer, offset: Int, width: Int) {
        val used = targetWidth(rect)
        val vertical = isVertical(rect)
        val (along, across) = readingSize(rect)
        val angle = if (vertical) rect.angle - (Math.PI / 2).toFloat() else rect.angle
        val cosine = cos(angle)
        val sine = sin(angle)
        val plane = HEIGHT * width
        for (row in 0 until HEIGHT) {
            val v = ((row + 0.5f) / HEIGHT - 0.5f) * across
            for (column in 0 until used) {
                val u = ((column + 0.5f) / used - 0.5f) * along
                val x = (rect.centerX + u * cosine - v * sine - 0.5f).coerceIn(0f, image.width - 1f)
                val y = (rect.centerY + u * sine + v * cosine - 0.5f).coerceIn(0f, image.height - 1f)
                val x0 = min(x.toInt(), max(0, image.width - 2))
                val y0 = min(y.toInt(), max(0, image.height - 2))
                val right = min(x0 + 1, image.width - 1)
                val lower = min(y0 + 1, image.height - 1)
                val a = image[x0, y0]
                val b = image[right, y0]
                val c = image[x0, lower]
                val d = image[right, lower]
                val at = offset + row * width + column
                out.put(at, normalize(mix(a.blue, b.blue, c.blue, d.blue, x - x0, y - y0)))
                out.put(at + plane, normalize(mix(a.green, b.green, c.green, d.green, x - x0, y - y0)))
                out.put(at + 2 * plane, normalize(mix(a.red, b.red, c.red, d.red, x - x0, y - y0)))
            }
        }
    }

    /** CTC 贪心解码：每一步取最可能的字，去掉空白和连续重复。 */
    private fun decode(output: Tensor, slot: Int, usedShare: Float): RecognizedText {
        val steps = output.shape[1].toInt()
        val classes = output.shape[2].toInt()
        val text = StringBuilder()
        val positions = ArrayList<Float>()
        var confidence = 0f
        var emitted = 0
        var previous = 0
        for (step in 0 until steps) {
            val base = (slot * steps + step) * classes
            var best = 0
            for (index in 1 until classes) if (output.data[base + index] > output.data[base + best]) best = index
            if (best != 0 && best != previous) {
                val character = characters.getOrElse(best) { "" }
                text.append(character)
                repeat(character.length) { positions += ((step + 0.5f) / steps / usedShare).coerceIn(0f, 1f) }
                confidence += output.data[base + best]
                emitted++
            }
            previous = best
        }
        val average = if (emitted == 0) 0f else confidence / emitted
        return RecognizedText(text.toString(), average, positions.toFloatArray())
    }

    private companion object {
        const val HEIGHT = 48
        const val MIN_WIDTH = 320
        const val MAX_WIDTH = 3200
        const val BATCH = 6
        const val VERTICAL_RATIO = 2f
    }
}
