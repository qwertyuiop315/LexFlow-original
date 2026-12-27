package com.lexflow.pocket.ocr

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.model.Box
import kotlin.math.max
import kotlin.math.roundToInt

/** 图中的一行字。 */
class TextLine(val text: String, val box: Box, val confidence: Float, private val positions: FloatArray = FloatArray(0)) {
    /** 与右边的一块接成一行。 */
    fun joined(right: TextLine): TextLine {
        val whole = box.union(right.box)
        fun relocated(line: TextLine) =
            line.positions.map { (line.box.left + it * line.box.width - whole.left) / whole.width }
        return TextLine(text + right.text, whole, minOf(confidence, right.confidence), (relocated(this) + relocated(right)).toFloatArray())
    }

    /** 第 [from] 到 [until] 个字大致占的区域。 */
    fun boxOf(from: Int, until: Int): Box {
        if (positions.size != text.length || from >= until) return box
        val step = box.width.toFloat() / max(1, text.length)
        val left = box.left + positions[from] * box.width - step * CHARACTER_MARGIN
        val right = box.left + positions[until - 1] * box.width + step * CHARACTER_MARGIN
        return Box(max(box.left, left.roundToInt()), box.top, minOf(box.right, right.roundToInt()), box.bottom)
    }

    override fun toString(): String = "$text@$box"

    private companion object {
        const val CHARACTER_MARGIN = 0.9f
    }
}

/** 从图片里读出文字行。 */
fun interface TextReader {
    fun read(image: RgbImage): List<TextLine>
}

/** 本机识别：检测位置，再逐行识别。图片不离开设备。 */
class OnDeviceTextReader(
    private val detector: TextDetector,
    private val recognizer: TextRecognizer,
    private val minimumConfidence: Float = 0.5f,
) : TextReader {
    override fun read(image: RgbImage): List<TextLine> {
        val rows = RowCompleter(image).complete(detector.detect(image).map { it.rect })
        return recognizer
            .recognize(image, rows)
            .mapIndexed { index, result ->
                TextLine(MisreadFixes.apply(result.text), rows[index].bounds(), result.confidence, result.positions)
            }.filter { it.text.isNotBlank() && it.confidence >= minimumConfidence }
            .sortedWith(compareBy({ it.box.top }, { it.box.left }))
    }
}
