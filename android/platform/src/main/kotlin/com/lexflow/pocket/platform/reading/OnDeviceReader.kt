package com.lexflow.pocket.platform.reading

import com.lexflow.pocket.chat.ReadScreens
import com.lexflow.pocket.chat.ScreenshotReader
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.PromiseExtractor
import com.lexflow.pocket.language.Reading
import com.lexflow.pocket.matter.sha256
import com.lexflow.pocket.model.Transcript
import com.lexflow.pocket.ocr.OnDeviceTextReader
import com.lexflow.pocket.ocr.OnnxModel
import com.lexflow.pocket.ocr.TextDetector
import com.lexflow.pocket.ocr.TextRecognizer
import com.lexflow.pocket.semantics.ExampleClassifier
import com.lexflow.pocket.semantics.MeaningLikeness
import com.lexflow.pocket.semantics.OnnxSentenceEncoder
import com.lexflow.pocket.semantics.WordPieceTokenizer
import java.io.InputStream
import java.time.LocalDateTime
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** 模型清单里的一项。来源和许可证也会在「关于」页里列出来。 */
@Serializable
data class ModelEntry(val role: String, val file: String, val purpose: String, val source: String, val license: String, val sha256: String)

@Serializable
private data class ModelManifest(val models: List<ModelEntry>)

/** 各步用时，供性能自检和测试报告使用。 */
data class ReadingTime(val loadingMillis: Long, val readingMillis: Long, val images: Int)

/**
 * 手机上的识别和理解，全程不联网。
 *
 * 模型随安装包附带，用到时才装载，内存紧张时释放。
 * 同一时间只处理一批图片，避免几个入口同时触发时抢占处理器。
 */
class OnDeviceReader(private val asset: (String) -> InputStream) {
    private class Eyes(val reader: ScreenshotReader, private val models: List<OnnxModel>) {
        fun close() = models.forEach(OnnxModel::close)
    }

    private class Ears(val likeness: Likeness, private val encoder: OnnxSentenceEncoder) {
        fun close() = encoder.close()
    }

    private val threads = Runtime.getRuntime().availableProcessors().coerceIn(2, 4)
    private val working = Mutex()
    private var eyes: Eyes? = null
    private var ears: Ears? = null

    val models: List<ModelEntry> by lazy { asset("models/manifest.json").use { JSON.decodeFromString<ModelManifest>(it.readBytes().decodeToString()).models } }

    @Volatile
    var lastTime: ReadingTime? = null
        private set

    /** 读截图：认字、分清谁说的、拼成一段对话。 */
    suspend fun read(images: List<RgbImage>, capturedAt: LocalDateTime, onRead: (Int) -> Unit = {}): ReadScreens =
        work {
            val started = System.nanoTime()
            val loaded = eyes ?: openEyes().also { eyes = it }
            val ready = System.nanoTime()
            loaded.reader.read(images, capturedAt, onRead).also {
                lastTime = ReadingTime((ready - started) / NANOS, (System.nanoTime() - ready) / NANOS, images.size)
            }
        }

    /** 从对话里找出谁答应了什么。 */
    suspend fun understand(transcript: Transcript, subject: String?): Reading = work { PromiseExtractor(ExampleClassifier(meaning())).read(transcript, subject) }

    /** 需要按意思比较时用它：归类材料、找法条、认出是哪件事。 */
    suspend fun <T> compare(block: (Likeness) -> T): T = work { block(meaning()) }

    suspend fun release() =
        working.withLock {
            eyes?.close()
            ears?.close()
            eyes = null
            ears = null
        }

    private suspend fun <T> work(block: () -> T): T = withContext(Dispatchers.Default) { working.withLock { block() } }

    private fun meaning(): Likeness = (ears ?: openEars().also { ears = it }).likeness

    private fun openEyes(): Eyes {
        val detection = OnnxModel(weights("detection"), threads)
        val recognition = OnnxModel(weights("recognition"), threads)
        return Eyes(ScreenshotReader(OnDeviceTextReader(TextDetector(detection), TextRecognizer(recognition))), listOf(detection, recognition))
    }

    private fun openEars(): Ears {
        val encoder = OnnxSentenceEncoder(weights("sentence"), WordPieceTokenizer.read(weights("tokenizer").inputStream()), threads)
        return Ears(MeaningLikeness(encoder), encoder)
    }

    /** 每次装载都核对指纹，安装包被改过就不用。 */
    private fun weights(role: String): ByteArray {
        val entry = models.first { it.role == role }
        val content = asset("models/${entry.file}").use(InputStream::readBytes)
        check(sha256(content) == entry.sha256) { "${entry.file} 和清单里的指纹不一致" }
        return content
    }

    private companion object {
        const val NANOS = 1_000_000L
        val JSON = Json { ignoreUnknownKeys = true }
    }
}
