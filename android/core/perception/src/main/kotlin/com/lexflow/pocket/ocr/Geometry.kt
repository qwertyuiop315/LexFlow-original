package com.lexflow.pocket.ocr

import com.lexflow.pocket.model.Box
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.roundToInt
import kotlin.math.sin

data class Point(val x: Float, val y: Float)

/** 可以倾斜的矩形：中心、长宽和文字方向的倾角（弧度）。[width] 沿文字方向。 */
data class RotatedRect(val centerX: Float, val centerY: Float, val width: Float, val height: Float, val angle: Float) {
    /** 四边同时外扩 [distance]。 */
    fun expanded(distance: Float): RotatedRect = copy(width = width + 2 * distance, height = height + 2 * distance)

    fun scaled(horizontal: Float, vertical: Float): RotatedRect =
        copy(
            centerX = centerX * horizontal,
            centerY = centerY * vertical,
            width = width * hypot(cos(angle) * horizontal, sin(angle) * vertical),
            height = height * hypot(sin(angle) * horizontal, cos(angle) * vertical),
            angle = atan2(sin(angle) * vertical, cos(angle) * horizontal),
        )

    fun shifted(dy: Float): RotatedRect = copy(centerY = centerY + dy)

    fun contains(x: Float, y: Float): Boolean {
        val dx = x - centerX
        val dy = y - centerY
        return abs(dx * cos(angle) + dy * sin(angle)) <= width / 2 && abs(dy * cos(angle) - dx * sin(angle)) <= height / 2
    }

    fun bounds(): Box {
        val halfWidth = (abs(cos(angle)) * width + abs(sin(angle)) * height) / 2
        val halfHeight = (abs(sin(angle)) * width + abs(cos(angle)) * height) / 2
        return Box(
            (centerX - halfWidth).roundToInt(),
            (centerY - halfHeight).roundToInt(),
            (centerX + halfWidth).roundToInt(),
            (centerY + halfHeight).roundToInt(),
        )
    }
}

/** 凸包（Andrew 单调链），[points] 按 x、y 排好序后逆时针返回。 */
internal fun convexHull(points: List<Point>): List<Point> {
    val sorted = points.distinct().sortedWith(compareBy(Point::x, Point::y))
    if (sorted.size < 3) return sorted

    fun half(source: List<Point>): List<Point> {
        val chain = ArrayList<Point>()
        source.forEach { point ->
            while (chain.size >= 2 && cross(chain[chain.size - 2], chain.last(), point) <= 0) chain.removeAt(chain.size - 1)
            chain += point
        }
        return chain.dropLast(1)
    }
    return half(sorted) + half(sorted.asReversed())
}

private fun cross(o: Point, a: Point, b: Point): Float = (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)

/** 面积最小的外接矩形：它必有一条边贴着凸包的某条边，逐边试一遍即可。 */
internal fun minimumAreaRect(hull: List<Point>): RotatedRect {
    if (hull.size == 1) return RotatedRect(hull[0].x, hull[0].y, 0f, 0f, 0f)
    var best: RotatedRect? = null
    for (index in hull.indices) {
        val from = hull[index]
        val to = hull[(index + 1) % hull.size]
        val candidate = rectAlong(hull, atan2(to.y - from.y, to.x - from.x))
        val current = best
        if (current == null || candidate.width * candidate.height < current.width * current.height) best = candidate
    }
    return upright(checkNotNull(best))
}

private fun rectAlong(hull: List<Point>, angle: Float): RotatedRect {
    val cosine = cos(angle)
    val sine = sin(angle)
    var minU = Float.MAX_VALUE
    var maxU = -Float.MAX_VALUE
    var minV = Float.MAX_VALUE
    var maxV = -Float.MAX_VALUE
    hull.forEach { (x, y) ->
        val u = x * cosine + y * sine
        val v = y * cosine - x * sine
        minU = minOf(minU, u)
        maxU = maxOf(maxU, u)
        minV = minOf(minV, v)
        maxV = maxOf(maxV, v)
    }
    val u = (minU + maxU) / 2
    val v = (minV + maxV) / 2
    return RotatedRect(u * cosine - v * sine, u * sine + v * cosine, maxU - minU, maxV - minV, angle)
}

/** 把倾角归到 ±45° 以内，让 width 总是横向的那条边。 */
private fun upright(rect: RotatedRect): RotatedRect {
    val quarter = (Math.PI / 2).toFloat()
    var angle = rect.angle
    var width = rect.width
    var height = rect.height
    while (angle > quarter / 2) {
        angle -= quarter
        width = height.also { height = width }
    }
    while (angle < -quarter / 2) {
        angle += quarter
        width = height.also { height = width }
    }
    return RotatedRect(rect.centerX, rect.centerY, width, height, angle)
}
