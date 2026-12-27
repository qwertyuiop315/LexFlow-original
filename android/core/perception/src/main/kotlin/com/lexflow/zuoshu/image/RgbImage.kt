package com.lexflow.zuoshu.image

import com.lexflow.zuoshu.model.Box
import kotlin.math.abs
import kotlin.math.max

/** 与平台无关的图像，像素为 0xAARRGGBB。安卓和电脑端共用同一套识别代码。 */
class RgbImage(val width: Int, val height: Int, val pixels: IntArray) {
    init {
        require(width > 0 && height > 0 && pixels.size == width * height) { "图像尺寸与像素数量不符" }
    }

    operator fun get(x: Int, y: Int): Int = pixels[y * width + x]

    fun crop(box: Box): RgbImage {
        val left = box.left.coerceIn(0, width - 1)
        val top = box.top.coerceIn(0, height - 1)
        val right = box.right.coerceIn(left + 1, width)
        val bottom = box.bottom.coerceIn(top + 1, height)
        val out = IntArray((right - left) * (bottom - top))
        for (y in top until bottom) {
            pixels.copyInto(out, (y - top) * (right - left), y * width + left, y * width + right)
        }
        return RgbImage(right - left, bottom - top, out)
    }

    /** 返回一份涂黑了若干区域的图，用于分享前打码。 */
    fun covered(areas: List<Box>, color: Int = OPAQUE_BLACK): RgbImage {
        val out = pixels.copyOf()
        areas.forEach { area ->
            for (y in max(0, area.top) until minOf(height, area.bottom)) {
                out.fill(color, y * width + area.left.coerceIn(0, width), y * width + area.right.coerceIn(0, width))
            }
        }
        return RgbImage(width, height, out)
    }

    companion object {
        const val OPAQUE_BLACK: Int = 0xFF shl 24
    }
}

val Int.red: Int get() = this shr 16 and 0xFF
val Int.green: Int get() = this shr 8 and 0xFF
val Int.blue: Int get() = this and 0xFF

/** 两个颜色三个通道里差得最多的那个。 */
fun colorDistance(a: Int, b: Int): Int = maxOf(abs(a.red - b.red), abs(a.green - b.green), abs(a.blue - b.blue))
