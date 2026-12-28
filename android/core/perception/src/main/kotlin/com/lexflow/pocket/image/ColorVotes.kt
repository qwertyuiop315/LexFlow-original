package com.lexflow.pocket.image

/** 颜色投票：相近的颜色归到一起，返回得票最多的那组的平均色。 */
internal class ColorVotes {
    private class Bucket(var red: Long, var green: Long, var blue: Long, var count: Int)

    private val buckets = HashMap<Int, Bucket>()

    fun add(color: Int) {
        val key = (color.red shr 3 shl 10) or (color.green shr 3 shl 5) or (color.blue shr 3)
        val bucket = buckets.getOrPut(key) { Bucket(0, 0, 0, 0) }
        bucket.red += color.red
        bucket.green += color.green
        bucket.blue += color.blue
        bucket.count++
    }

    fun winner(): Int {
        val best = buckets.values.maxByOrNull { it.count } ?: return RgbImage.OPAQUE_BLACK
        val n = best.count
        return RgbImage.OPAQUE_BLACK or ((best.red / n).toInt() shl 16) or ((best.green / n).toInt() shl 8) or (best.blue / n).toInt()
    }
}
