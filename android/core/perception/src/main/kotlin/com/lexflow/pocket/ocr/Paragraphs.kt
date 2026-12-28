package com.lexflow.pocket.ocr

import kotlin.math.abs

/**
 * 把写到头折下来的行接成一段，一段一行。
 *
 * 认字是一行一行认的。「你先转」在上一行、「8000 过来」在下一行时，不接起来就看不出是在要钱。
 */
internal object Paragraphs {
    private const val SAME_SIZE = 0.3f
    private const val SAME_LEFT = 0.6f
    private const val CLOSE = 1.1f
    private const val FULL = 1.5f

    fun of(lines: List<TextLine>): List<String> {
        // 一栏文字里最靠右的那行写到了头；离它不到一个半字的，也算写到了头。
        val columns = mutableListOf<MutableList<TextLine>>()
        lines.forEach { line -> columns.lastOrNull()?.takeIf { continues(it.last(), line) }?.add(line) ?: columns.add(mutableListOf(line)) }
        return columns.flatMap { column ->
            val edge = column.maxOf { it.box.right }
            column.fold(mutableListOf<StringBuilder>() to true) { (paragraphs, starting), line ->
                if (starting) paragraphs += StringBuilder(line.text) else paragraphs.last().append(line.text)
                paragraphs to (edge - line.box.right > line.box.height * FULL)
            }.first.map(StringBuilder::toString)
        }
    }

    /** 紧挨着上一行、左边对齐、字一样大，才是同一栏。 */
    private fun continues(above: TextLine, below: TextLine): Boolean {
        val size = above.box.height
        return abs(size - below.box.height) <= size * SAME_SIZE &&
            abs(above.box.left - below.box.left) <= size * SAME_LEFT &&
            below.box.top - above.box.bottom in -size / 2..(size * CLOSE).toInt()
    }
}
