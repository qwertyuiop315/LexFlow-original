package com.lexflow.zuoshu.ocr

import com.lexflow.zuoshu.image.ColorVotes
import com.lexflow.zuoshu.image.RgbImage
import com.lexflow.zuoshu.image.colorDistance
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * 补回检测模型漏掉的行首行尾。
 *
 * 模型常漏掉孤立的短符号，如「（三）」、单个数字，而金额和日期恰好爱以它们开头结尾。
 * 截图的底色是平的，所以可以沿着已找到的行向两侧看：还有笔画就把范围扩过去，
 * 碰到气泡边框或一段空白再停。扩完后连在一起的几块合成一行，识别时上下文也更完整。
 */
internal class RowCompleter(private val image: RgbImage) {
    fun complete(regions: List<RotatedRect>): List<RotatedRect> {
        val (level, slanted) = regions.partition { abs(it.angle) < MAX_SLANT && it.height <= it.width * 4 }
        val rows = mutableListOf<Row>()
        level.map(::extended).sortedBy { it.left }.forEach { row ->
            val home = rows.firstOrNull { it.sameLine(row) && row.left <= it.right + 1 }
            if (home != null) home.absorb(row) else rows += row
        }
        return rows.map { it.rect() } + slanted
    }

    private class Row(var left: Float, var top: Float, var right: Float, var bottom: Float) {
        val height get() = bottom - top

        fun sameLine(other: Row) = min(bottom, other.bottom) - max(top, other.top) > min(height, other.height) * 0.6f

        fun absorb(other: Row) {
            right = max(right, other.right)
            top = min(top, other.top)
            bottom = max(bottom, other.bottom)
        }

        fun rect() = RotatedRect((left + right) / 2, (top + bottom) / 2, right - left, height, 0f)
    }

    private fun extended(rect: RotatedRect): Row {
        val row = Row(rect.centerX - rect.width / 2, rect.centerY - rect.height / 2, rect.centerX + rect.width / 2, rect.centerY + rect.height / 2)
        val inset = row.height * 0.12f
        val rows = (row.top + inset).toInt().coerceIn(0, image.height - 1)..(row.bottom - inset).toInt().coerceIn(0, image.height - 1)
        val color = background(row, rows)
        row.right = lastInk(row.right.toInt(), 1, rows, color, row.height)?.let { it + row.height * MARGIN } ?: row.right
        row.left = lastInk(row.left.toInt(), -1, rows, color, row.height)?.let { it - row.height * MARGIN } ?: row.left
        return row
    }

    private fun background(row: Row, rows: IntRange): Int {
        val votes = ColorVotes()
        val columns = max(0, row.left.toInt())..min(image.width - 1, row.right.toInt())
        for (y in listOf(row.top.toInt(), row.bottom.toInt())) {
            for (x in columns step 2) votes.add(image[x, y.coerceIn(0, image.height - 1)])
        }
        for (y in rows step 2) {
            votes.add(image[columns.first, y])
            votes.add(image[columns.last, y])
        }
        return votes.winner()
    }

    /**
     * 从 [start] 向外走，返回最远的笔画位置；没有多出来的笔画就返回空。
     *
     * 圆角边框和圆形头像也会让颜色慢慢变化。区别在于字写完会重新露出底色，
     * 而边框不会，所以一段笔画要等后面出现空白才算数。
     */
    private fun lastInk(start: Int, step: Int, rows: IntRange, color: Int, height: Float): Int? {
        var confirmed: Int? = null
        var pending: Int? = null
        var run = 0
        var solid = 0
        var blank = 0
        var x = start + step
        while (x in 0 until image.width && blank < height * MAX_GAP) {
            val ink = rows.count { colorDistance(image[x, it], color) > INK }
            // 整列都是别的颜色，可能是「医」的竖笔，也可能是边框；竖笔很细，边框外面一直都是。
            solid = if (ink > (rows.last - rows.first) * 0.85f) solid + 1 else 0
            if (ink == 0) {
                blank++
                run = 0
                if (blank == CLOSED) confirmed = pending ?: confirmed
            } else {
                if (++run > height * LONGEST_STROKE || solid > height * THICKEST_STROKE) break
                blank = 0
                pending = x
            }
            x += step
        }
        return confirmed?.takeIf { abs(it - start) > height * MIN_GAIN }
    }

    private companion object {
        const val MAX_SLANT = 0.03f
        const val INK = 60
        const val MAX_GAP = 0.9f
        const val MIN_GAIN = 0.12f
        const val MARGIN = 0.12f

        /** 连续几列都是底色，才算这个字写完了。 */
        const val CLOSED = 2
        const val LONGEST_STROKE = 1.6f
        const val THICKEST_STROKE = 0.25f
    }
}
