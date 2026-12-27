package com.lexflow.zuoshu.privacy

import com.lexflow.zuoshu.image.RgbImage
import com.lexflow.zuoshu.model.Box
import com.lexflow.zuoshu.ocr.TextLine
import kotlin.math.abs

/** 截图打码：分享或移交前，把图里的号码、地址和称呼涂掉。 */
object ScreenshotMask {
    /** 要涂掉的区域。识别时记下了每个字的位置，所以只涂号码本身，不涂整行。 */
    fun areas(lines: List<TextLine>, names: Collection<String> = emptyList()): List<Box> =
        lines.flatMap { line -> SensitiveScanner.scan(line.text, names).map { line.boxOf(it.span.start, it.span.end) } } +
            lines.flatMap { line -> brokenAcross(generateSequence(line) { nextRow(it, lines) }.take(MOST_ROWS).toList(), names) }

    fun apply(image: RgbImage, lines: List<TextLine>, names: Collection<String> = emptyList()): RgbImage =
        image.covered(areas(lines, names))

    /** 卡号、地址常在气泡里折成两三行，单看哪一行都只有半截。接起来再找，找到的按行拆开涂。 */
    private fun brokenAcross(rows: List<TextLine>, names: Collection<String>): List<Box> {
        val starts = rows.runningFold(0) { at, row -> at + row.text.length }
        return SensitiveScanner.scan(rows.joinToString("") { it.text }, names)
            .filter { found -> starts.any { it > found.span.start && it < found.span.end } }
            .flatMap { found ->
                rows.mapIndexedNotNull { index, row ->
                    val from = (found.span.start - starts[index]).coerceAtLeast(0)
                    val until = (found.span.end - starts[index]).coerceAtMost(row.text.length)
                    if (from < until) row.boxOf(from, until) else null
                }
            }
    }

    /** 紧挨在下面、左边对齐的那一行。 */
    private fun nextRow(line: TextLine, lines: List<TextLine>): TextLine? =
        lines.filter { it.box.top > line.box.centerY && it.box.top - line.box.bottom < line.box.height && abs(it.box.left - line.box.left) < line.box.height }
            .minByOrNull { it.box.top }

    private const val MOST_ROWS = 3
}
