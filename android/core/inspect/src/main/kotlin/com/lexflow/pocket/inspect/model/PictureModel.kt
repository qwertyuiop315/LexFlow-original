package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.ocr.TensorModel
import com.lexflow.pocket.ocr.directFloats
import java.nio.FloatBuffer
import kotlin.math.exp
import kotlin.math.min

/**
 * 看画面的模型 Community Forensics，找和 AI 图相似的细小痕迹。
 *
 * 预处理和训练时一样：短边缩放到 440，只看正中 384×384 的一块。
 */
class PictureModel(private val model: TensorModel) : AutoCloseable by model {
    /** 0 到 1，越高越像 AI 图。画面太小时看不了，返回空。 */
    fun score(image: RgbImage): Double? {
        if (min(image.width, image.height) < SMALLEST) return null
        val logit = model.run(prepared(image), longArrayOf(1, 3, SIDE.toLong(), SIDE.toLong())).data.single()
        return 1 / (1 + exp(-logit.toDouble()))
    }

    internal fun prepared(image: RgbImage): FloatBuffer {
        val scale = SHORT_SIDE / min(image.width, image.height)
        val width = (image.width * scale).toInt()
        val height = (image.height * scale).toInt()
        val view = Bicubic.square(image, width, height, (width - SIDE) / 2, (height - SIDE) / 2, SIDE)
        val input = directFloats(3 * view.size)
        for (channel in 0 until 3) {
            for (at in view.indices) {
                val level = (view[at] shr (16 - 8 * channel)) and 0xFF
                input.put(channel * view.size + at, (level / 255f - MEAN[channel]) / DEVIATION[channel])
            }
        }
        return input
    }

    private companion object {
        const val SHORT_SIDE = 440.0
        const val SIDE = 384
        const val SMALLEST = 32

        /** 训练时各颜色的均值和标准差，按红绿蓝排。 */
        val MEAN = floatArrayOf(0.48145466f, 0.4578275f, 0.40821073f)
        val DEVIATION = floatArrayOf(0.26862954f, 0.26130258f, 0.27577711f)
    }
}
