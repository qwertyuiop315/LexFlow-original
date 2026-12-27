package com.lexflow.pocket.ocr

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.image.blue
import com.lexflow.pocket.image.green
import com.lexflow.pocket.image.red
import java.nio.FloatBuffer
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** 检测参数。阈值沿用 PP-OCRv4 的公开配置。 */
data class DetectorConfig(
    /** 短边缩放到这个长度。越小越快，但小字会漏。 */
    val shortSide: Int = 736,
    val binaryThreshold: Float = 0.3f,
    val boxThreshold: Float = 0.5f,
    val expandRatio: Float = 1.6f,
    /** 长截图切块时每块的高宽比，以及相邻两块重叠的比例。 */
    val tileAspect: Float = 2.4f,
    val tileOverlap: Float = 0.08f,
)

data class TextRegion(val rect: RotatedRect, val score: Float)

/** 找出图中每行文字的位置。模型为 PP-OCRv4 检测模型，前后处理为自行实现。 */
class TextDetector(private val model: TensorModel, private val config: DetectorConfig = DetectorConfig()) {
    fun detect(image: RgbImage): List<TextRegion> {
        val tileHeight = (image.width * config.tileAspect).roundToInt()
        if (image.height <= tileHeight * SLIGHTLY_TALLER) return detectTile(image, 0, image.height)
        // 整张长截图一次送进模型会缩得看不清，所以切成有重叠的几块，再合并接缝处重复的行。
        val step = (tileHeight * (1 - config.tileOverlap)).roundToInt()
        val regions = mutableListOf<TextRegion>()
        var top = 0
        while (true) {
            val bottom = min(top + tileHeight, image.height)
            detectTile(image, top, bottom).forEach { region -> mergeInto(regions, region) }
            if (bottom == image.height) return regions
            top += step
        }
    }

    private fun detectTile(image: RgbImage, top: Int, bottom: Int): List<TextRegion> {
        val height = bottom - top
        val ratio = config.shortSide.toFloat() / min(image.width, height)
        val scale = if (ratio < 1f || min(image.width, height) < SMALL_IMAGE) ratio else 1f
        val targetWidth = max(1, (image.width * scale / STRIDE).roundToInt()) * STRIDE
        val targetHeight = max(1, (height * scale / STRIDE).roundToInt()) * STRIDE
        val input = directFloats(3 * targetWidth * targetHeight)
        writeScaled(image, top, height, input, targetWidth, targetHeight)
        val output = model.run(input, longArrayOf(1, 3, targetHeight.toLong(), targetWidth.toLong()))
        val map = ProbabilityMap(output.data, targetWidth, targetHeight)
        val horizontal = image.width.toFloat() / targetWidth
        val vertical = height.toFloat() / targetHeight
        return map.regions(config).map { it.copy(rect = it.rect.scaled(horizontal, vertical).shifted(top.toFloat())) }
    }

    /** 双线性缩放并归一化到 [-1, 1]，通道顺序为 BGR，与模型训练时一致。 */
    private fun writeScaled(image: RgbImage, top: Int, height: Int, out: FloatBuffer, targetWidth: Int, targetHeight: Int) {
        val plane = targetWidth * targetHeight
        val x0 = IntArray(targetWidth)
        val weightX = FloatArray(targetWidth)
        for (x in 0 until targetWidth) {
            val source = ((x + 0.5f) * image.width / targetWidth - 0.5f).coerceIn(0f, image.width - 1f)
            x0[x] = min(source.toInt(), max(0, image.width - 2))
            weightX[x] = source - x0[x]
        }
        for (y in 0 until targetHeight) {
            val source = ((y + 0.5f) * height / targetHeight - 0.5f).coerceIn(0f, height - 1f)
            val y0 = min(source.toInt(), max(0, height - 2))
            val weightY = source - y0
            val upper = (top + y0) * image.width
            val lower = (top + min(y0 + 1, height - 1)) * image.width
            for (x in 0 until targetWidth) {
                val right = min(x0[x] + 1, image.width - 1)
                val a = image.pixels[upper + x0[x]]
                val b = image.pixels[upper + right]
                val c = image.pixels[lower + x0[x]]
                val d = image.pixels[lower + right]
                val wx = weightX[x]
                val at = y * targetWidth + x
                out.put(at, normalize(mix(a.blue, b.blue, c.blue, d.blue, wx, weightY)))
                out.put(plane + at, normalize(mix(a.green, b.green, c.green, d.green, wx, weightY)))
                out.put(2 * plane + at, normalize(mix(a.red, b.red, c.red, d.red, wx, weightY)))
            }
        }
    }

    private fun mergeInto(regions: MutableList<TextRegion>, region: TextRegion) {
        val box = region.rect.bounds()
        val duplicate =
            regions.indexOfFirst {
                val other = it.rect.bounds()
                val overlapX = min(box.right, other.right) - max(box.left, other.left)
                val overlapY = min(box.bottom, other.bottom) - max(box.top, other.top)
                overlapX > 0.5f * min(box.width, other.width) && overlapY > 0.4f * min(box.height, other.height)
            }
        when {
            duplicate < 0 -> regions += region
            // 被接缝切掉一半的行更窄更矮，保留完整的那份。
            box.width * box.height > regions[duplicate].rect.bounds().let { it.width * it.height } ->
                regions[duplicate] = region
        }
    }

    private companion object {
        const val STRIDE = 32
        const val SMALL_IMAGE = 480
        const val SLIGHTLY_TALLER = 1.15f
    }
}

internal fun mix(a: Int, b: Int, c: Int, d: Int, x: Float, y: Float): Float {
    val upper = a + (b - a) * x
    val lower = c + (d - c) * x
    return upper + (lower - upper) * y
}

internal fun normalize(value: Float): Float = value / 127.5f - 1f
