package com.lexflow.zuoshu.ocr

import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/** 检测模型输出的「这里是不是文字」概率图，以及从中取出文字行的后处理。 */
internal class ProbabilityMap(private val values: FloatArray, private val width: Int, private val height: Int) {
    fun regions(config: DetectorConfig): List<TextRegion> {
        val mask = dilated(config.binaryThreshold)
        return components(mask).mapNotNull { outline ->
            val rect = minimumAreaRect(convexHull(outline))
            val shortSide = min(rect.width, rect.height)
            if (shortSide < MIN_SIDE) return@mapNotNull null
            val score = meanInside(rect)
            if (score < config.boxThreshold) return@mapNotNull null
            // 模型学的是缩小后的文字核心区，按「面积 ÷ 周长」的比例外扩回完整的行。
            val distance = rect.width * rect.height * config.expandRatio / (2 * (rect.width + rect.height))
            TextRegion(rect.expanded(distance), score)
        }
    }

    /** 二值化后向右下各扩一个像素，接上断开的笔画。 */
    private fun dilated(threshold: Float): BooleanArray {
        val mask = BooleanArray(width * height)
        for (y in 0 until height) {
            for (x in 0 until width) {
                if (values[y * width + x] <= threshold) continue
                val right = min(x + 1, width - 1)
                val below = min(y + 1, height - 1)
                mask[y * width + x] = true
                mask[y * width + right] = true
                mask[below * width + x] = true
                mask[below * width + right] = true
            }
        }
        return mask
    }

    /** 八邻域连通块。只留每行最左和最右的点：求凸包够用，点数也少得多。 */
    private fun components(mask: BooleanArray): List<List<Point>> {
        val found = mutableListOf<List<Point>>()
        val stack = IntArray(width * height)
        for (start in mask.indices) {
            if (!mask[start]) continue
            val leftmost = HashMap<Int, Int>()
            val rightmost = HashMap<Int, Int>()
            var size = 0
            stack[size++] = start
            mask[start] = false
            while (size > 0) {
                val at = stack[--size]
                val x = at % width
                val y = at / width
                leftmost[y] = min(leftmost[y] ?: x, x)
                rightmost[y] = max(rightmost[y] ?: x, x)
                for (ny in max(0, y - 1)..min(height - 1, y + 1)) {
                    for (nx in max(0, x - 1)..min(width - 1, x + 1)) {
                        val next = ny * width + nx
                        if (mask[next]) {
                            mask[next] = false
                            stack[size++] = next
                        }
                    }
                }
            }
            found +=
                leftmost.map { (y, x) -> Point(x.toFloat(), y.toFloat()) } +
                rightmost.map { (y, x) -> Point(x.toFloat(), y.toFloat()) }
        }
        return found
    }

    private fun meanInside(rect: RotatedRect): Float {
        val bounds = rect.bounds()
        var sum = 0.0
        var count = 0
        for (y in max(0, floor(bounds.top.toFloat()).toInt())..min(height - 1, ceil(bounds.bottom.toFloat()).toInt())) {
            for (x in max(0, bounds.left)..min(width - 1, bounds.right)) {
                if (rect.contains(x.toFloat(), y.toFloat())) {
                    sum += values[y * width + x]
                    count++
                }
            }
        }
        return if (count == 0) 0f else (sum / count).toFloat()
    }

    private companion object {
        const val MIN_SIDE = 3f
    }
}
