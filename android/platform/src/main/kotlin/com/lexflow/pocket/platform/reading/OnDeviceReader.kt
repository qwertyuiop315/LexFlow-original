package com.lexflow.pocket.platform.reading

import com.lexflow.pocket.chat.ReadScreens
import com.lexflow.pocket.chat.ScreenshotReader
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.inspect.model.Dictation
import com.lexflow.pocket.inspect.model.FrameScore
import com.lexflow.pocket.inspect.model.PictureModel
import com.lexflow.pocket.inspect.model.PictureReading
import com.lexflow.pocket.inspect.model.Recording
import com.lexflow.pocket.inspect.model.SpeechFinder
import com.lexflow.pocket.inspect.model.SpeechModel
import com.lexflow.pocket.inspect.model.SpokenReading
import com.lexflow.pocket.inspect.model.WritingModel
import com.lexflow.pocket.inspect.model.WritingReading
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.matter.sha256
import com.lexflow.pocket.ocr.OnDeviceTextReader
import com.lexflow.pocket.ocr.OnnxModel
import com.lexflow.pocket.ocr.TextDetector
import com.lexflow.pocket.ocr.TextRecognizer
import com.lexflow.pocket.semantics.MeaningLikeness
import com.lexflow.pocket.semantics.OnnxSentenceEncoder
import com.lexflow.pocket.semantics.WordPieceTokenizer
import java.io.InputStream
import java.time.LocalDateTime
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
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
 * 同一时间只做一件事，避免几个入口同时触发时抢占处理器。
 */
class OnDeviceReader(private val asset: (String) -> InputStream) {
    private class Eyes(val reader: ScreenshotReader, private val models: List<OnnxModel>) : AutoCloseable {
        override fun close() = models.forEach(OnnxModel::close)
    }

    private class Ears(val likeness: Likeness, private val encoder: OnnxSentenceEncoder) : AutoCloseable {
        override fun close() = encoder.close()
    }

    /** 用到时才装载的一组模型，释放以后还能再装。 */
    private class Kept<T : AutoCloseable>(private val load: () -> T) {
        private var value: T? = null

        fun get(): T = value ?: load().also { value = it }

        fun release() {
            value?.close()
            value = null
        }
    }

    private val threads = Runtime.getRuntime().availableProcessors().coerceIn(2, 4)
    private val working = Mutex()
    private val eyes = Kept(::openEyes)
    private val ears = Kept(::openEars)
    private val pictures = Kept { PictureModel(open("picture")) }
    private val dictations = Kept { Dictation(SpeechFinder(alone("speech")), SpeechModel(alone("dictation-encoder"), alone("dictation-decoder"), alone("dictation-joiner"))) }
    private val writings by lazy { JSON.decodeFromString<WritingModel>(weights("writing").decodeToString()) }

    val models: List<ModelEntry> by lazy { asset("models/manifest.json").use { JSON.decodeFromString<ModelManifest>(it.readBytes().decodeToString()).models } }

    @Volatile
    var lastTime: ReadingTime? = null
        private set

    /** 读截图：认字、分清谁说的、拼成一段对话。 */
    suspend fun read(images: List<RgbImage>, capturedAt: LocalDateTime, onRead: (Int) -> Unit = {}): ReadScreens =
        work {
            val started = System.nanoTime()
            val loaded = eyes.get()
            val ready = System.nanoTime()
            loaded.reader.read(images, capturedAt, onRead).also {
                lastTime = ReadingTime((ready - started) / NANOS, (System.nanoTime() - ready) / NANOS, images.size)
            }
        }

    /** 需要按意思比较时用它：归类材料、找法条、认出是哪件事。 */
    suspend fun <T> compare(block: (Likeness) -> T): T = work { block(ears.get().likeness) }

    /** 看画面像不像 AI 图，每看完一帧报一次。太小的画面看不了，跳过。 */
    suspend fun picture(frames: List<Frame>, onSeen: (done: Int) -> Unit = {}): PictureReading {
        val context = currentCoroutineContext()
        return work {
            val scores =
                frames.mapIndexedNotNull { index, frame ->
                    context.ensureActive()
                    pictures.get().score(frame.image).also { onSeen(index + 1) }?.let { FrameScore(it, frame.seconds) }
                }
            PictureReading(scores)
        }
    }

    /** 把录音里的普通话写成字，按时间分句，没人说话就一句也没有。长录音要听一会儿，中途取消，写完手上这一句就停。 */
    suspend fun listen(recording: Recording): SpokenReading {
        val context = currentCoroutineContext()
        return work { dictations.get().listen(recording) { context.ensureActive() } }
    }

    /** 看中文的写作风格像不像 AI。 */
    suspend fun writing(text: String): WritingReading = work { writings.read(text) }

    suspend fun release() = working.withLock { listOf(eyes, ears, pictures, dictations).forEach { it.release() } }

    private suspend fun <T> work(block: () -> T): T = withContext(Dispatchers.Default) { working.withLock { block() } }

    private fun openEyes(): Eyes {
        val detection = open("detection")
        val recognition = open("recognition")
        return Eyes(ScreenshotReader(OnDeviceTextReader(TextDetector(detection), TextRecognizer(recognition))), listOf(detection, recognition))
    }

    private fun openEars(): Ears {
        val encoder = OnnxSentenceEncoder(weights("sentence"), WordPieceTokenizer.read(weights("tokenizer").inputStream()), threads)
        return Ears(MeaningLikeness(encoder), encoder)
    }

    private fun open(role: String) = OnnxModel(weights(role), threads)

    /** 听写的模型很小，一次只算零点几秒的声音。多开几个线程，时间都花在互相等上，实测反而慢好几倍。 */
    private fun alone(role: String) = OnnxModel(weights(role), threads = 1)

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
