package com.lexflow.pocket.evaluate

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.ocr.DetectorConfig
import com.lexflow.pocket.ocr.OnDeviceTextReader
import com.lexflow.pocket.ocr.OnnxModel
import com.lexflow.pocket.ocr.TextDetector
import com.lexflow.pocket.ocr.TextRecognizer
import java.io.File
import java.security.MessageDigest
import javax.imageio.ImageIO
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

fun loadImage(file: File): RgbImage {
    val image = requireNotNull(ImageIO.read(file)) { "读不了图片：$file" }
    return RgbImage(image.width, image.height, image.getRGB(0, 0, image.width, image.height, null, 0, image.width))
}

/** 识别权重放在 backend/models/ocr，手机端和服务端用同一份；加载前按清单核对指纹。 */
class OcrWeights(private val directory: File) {
    private val entries =
        Json.parseToJsonElement(directory.resolve("manifest.json").readText()).jsonObject.getValue("models").jsonArray
            .map { it.jsonObject }.associateBy { it.getValue("role").jsonPrimitive.content }

    fun reader(threads: Int, config: DetectorConfig, minimumConfidence: Float): OnDeviceTextReader =
        OnDeviceTextReader(TextDetector(load("detection", threads), config), TextRecognizer(load("recognition", threads)), minimumConfidence)

    private fun load(role: String, threads: Int): OnnxModel {
        val entry = entries.getValue(role)
        val file = directory.resolve(entry.getValue("file").jsonPrimitive.content)
        require(file.isFile) { "缺少 $file，请先运行 python backend/scripts/install_ocr_models.py" }
        val bytes = file.readBytes()
        val actual = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        require(actual == entry.getValue("sha256").jsonPrimitive.content) { "${file.name} 与清单里的指纹不一致" }
        return OnnxModel(bytes, threads)
    }
}
