package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.image.blue
import com.lexflow.pocket.image.green
import com.lexflow.pocket.image.red
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * 双三次缩放，结果和电脑端用的 PIL 逐位相同。
 *
 * 模型看的是细小的痕迹，换一种缩放方法分数就会变，所以取整的办法也照着来：
 * 先横后竖，权重换成 22 位小数的定点数，每一遍的结果都四舍五入到 0 到 255。
 */
internal object Bicubic {
    private const val FRACTION = 22
    private const val HALF = 1 shl (FRACTION - 1)

    /** 把 [image] 缩放到 [width]×[height]，只算从 ([left], [top]) 开始、边长 [side] 的那一块。 */
    fun square(image: RgbImage, width: Int, height: Int, left: Int, top: Int, side: Int): IntArray {
        val across = Taps(image.width, width, left, side)
        val down = Taps(image.height, height, top, side)
        val firstRow = down.start.first()
        // 横着缩完，几千万像素只剩几百列，竖着缩时不用再碰原图。
        val narrow = IntArray((down.end - firstRow) * side)
        for (row in firstRow until down.end) {
            for (x in 0 until side) {
                narrow[(row - firstRow) * side + x] = blend(across.weights[x]) { image.pixels[row * image.width + across.start[x] + it] }
            }
        }
        return IntArray(side * side) { at ->
            val column = (down.start[at / side] - firstRow) * side + at % side
            blend(down.weights[at / side]) { narrow[column + it * side] }
        }
    }

    /** 三个颜色各自加权相加。双三次的权重有负数，加出来可能越界，要截回 0 到 255。 */
    private inline fun blend(weights: IntArray, color: (Int) -> Int): Int {
        var red = HALF
        var green = HALF
        var blue = HALF
        for (i in weights.indices) {
            val pixel = color(i)
            red += pixel.red * weights[i]
            green += pixel.green * weights[i]
            blue += pixel.blue * weights[i]
        }
        return (level(red) shl 16) or (level(green) shl 8) or level(blue)
    }

    private fun level(sum: Int): Int = (sum shr FRACTION).coerceIn(0, 255)

    /** 一条边从 [source] 缩放到 [target] 时，第 [from] 个起的 [count] 个点各由哪些原始像素加权得到。 */
    private class Taps(source: Int, target: Int, from: Int, count: Int) {
        val start = IntArray(count)
        val weights: Array<IntArray>
        val end: Int

        init {
            val step = source.toDouble() / target
            // 缩小时取样范围跟着放宽，每个原始像素都算到，才不会出锯齿。
            val spread = max(step, 1.0)
            val narrowing = 1 / spread
            weights =
                Array(count) { index ->
                    val center = (from + index + 0.5) * step
                    val first = max(0, (center - 2 * spread + 0.5).toInt())
                    val last = min(source, (center + 2 * spread + 0.5).toInt())
                    val exact = DoubleArray(last - first) { cubic((it + first - center + 0.5) * narrowing) }
                    val sum = exact.sum()
                    start[index] = first
                    IntArray(exact.size) { fixed(exact[it] / sum) }
                }
            end = start.last() + weights.last().size
        }

        private fun fixed(weight: Double): Int = (weight * (1 shl FRACTION) + if (weight < 0) -0.5 else 0.5).toInt()

        /** 双三次核，参数取 -0.5。 */
        private fun cubic(distance: Double): Double {
            val x = abs(distance)
            return when {
                x < 1 -> (1.5 * x - 2.5) * x * x + 1
                x < 2 -> (((x - 5) * x + 8) * x - 4) * -0.5
                else -> 0.0
            }
        }
    }
}
