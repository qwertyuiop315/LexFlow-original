package com.lexflow.pocket.platform.inspect

import android.content.Context
import com.lexflow.pocket.chat.ReadScreens
import com.lexflow.pocket.inspect.Judge
import com.lexflow.pocket.inspect.LabelReader
import com.lexflow.pocket.inspect.Reading
import com.lexflow.pocket.inspect.SeenText
import com.lexflow.pocket.inspect.file.FileMarks
import com.lexflow.pocket.inspect.model.SpokenReading
import com.lexflow.pocket.language.PloyReader
import com.lexflow.pocket.matter.sha256
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.platform.reading.Frame
import com.lexflow.pocket.platform.reading.Images
import com.lexflow.pocket.platform.reading.OnDeviceReader
import com.lexflow.pocket.platform.reading.Sounds
import com.lexflow.pocket.platform.reading.UnreadableImage
import com.lexflow.pocket.platform.reading.UriSource
import com.lexflow.pocket.platform.reading.Videos
import java.io.IOException
import java.security.MessageDigest
import java.time.Clock
import java.time.LocalDateTime
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** 鉴别的几步，按这个顺序做：能当场核对的先查，模型估计的后看。 */
enum class Stage(val label: String, val media: Set<Media>) {
    FINGERPRINT("算文件指纹", Media.entries.toSet()),
    MARKS("查文件里的标识和凭证", setOf(Media.IMAGE, Media.VIDEO, Media.AUDIO)),
    WORDS("找写明「AI 生成」的字", setOf(Media.IMAGE, Media.VIDEO, Media.TEXT)),
    PICTURE("看画面里的痕迹", setOf(Media.IMAGE, Media.VIDEO)),
    SOUND("听听说了什么", setOf(Media.VIDEO, Media.AUDIO)),
    WRITING("看文字的写法", setOf(Media.TEXT)),
}

enum class StepState { WAITING, WORKING, DONE, FAILED }

/** 界面上逐条亮起来的一步。[note] 是这一步看到了什么，或者为什么没看成，[millis] 是用了多久。 */
data class Step(val stage: Stage, val state: StepState = StepState.WAITING, val note: String? = null, val millis: Long = 0)

/** 一份内容鉴别完的全部结果，还没有存。 */
class Examined(
    val specimen: Specimen,
    val sha256: String,
    val inspection: Inspection,
    /** 画面上认出来的字，加上录音里听出来的话。 */
    val text: String?,
    val screens: ReadScreens?,
    /** 列表里显示的小图。 */
    val preview: ByteArray?,
    /** 文件自己记着的拍摄或截图时间。 */
    val takenAt: LocalDateTime?,
)

/** 把一份内容从头到尾看一遍。全程在手机上完成，不联网；哪一步没看成就写明原因，别的照样看。 */
class Inspector(private val context: Context, private val reader: OnDeviceReader, private val clock: Clock) {
    suspend fun inspect(specimen: Specimen, onStep: (List<Step>) -> Unit = {}): Examined = withContext(Dispatchers.Default) { Examination(specimen, onStep).run() }

    private inner class Examination(private val specimen: Specimen, private val onStep: (List<Step>) -> Unit) {
        private var steps = Stage.entries.filter { specimen.media in it.media }.map { Step(it) }
        private val readings = mutableListOf<Reading>()
        private val engine = mutableListOf<String>()
        private var takenAt: LocalDateTime? = null

        suspend fun run(): Examined {
            val started = System.nanoTime()
            val at = clock.instant()
            onStep(steps)
            val digest = checkNotNull(step(Stage.FINGERPRINT, note = { "SHA-256 ${it.take(SHOWN)}…" }) { fingerprint() }) { "读不到这份内容" }
            step(Stage.MARKS, ::brief) { marks() }
            val frames = frames()
            val seen = step(Stage.WORDS, { it.note }) { words(frames.orEmpty()) }
            if (frames != null) step(Stage.PICTURE, ::brief) { if (seen?.screens?.isChat == true) ChatScreen else picture(frames) }
            val spoken = step(Stage.SOUND, ::brief) { sound() }
            if (Stage.WRITING.runs) step(Stage.WRITING, ::brief) { if (OnlyLink in readings) null else reader.writing(specimen.words.orEmpty()).also { used("writing") } }
            val text = listOfNotNull(seen?.text, spoken?.text).filter { it.isNotEmpty() }.joinToString("\n").ifEmpty { null }
            val judgement = Judge.decide(readings, specimen.arrival)
            val inspection =
                Inspection(
                    media = specimen.media,
                    arrival = specimen.arrival,
                    verdict = judgement.verdict,
                    cards = judgement.cards,
                    signs = text?.let(PloyReader::read).orEmpty(),
                    engine = engine,
                    at = at,
                    millis = (System.nanoTime() - started) / NANOS,
                )
            return Examined(specimen, digest, inspection, text, seen?.screens, frames?.let { Images.thumbnail(it[it.size / 2].image) }, takenAt)
        }

        /** 做一步，把进展告诉界面。读不了的写成一张卡片，免得用户以为看过了。 */
        private suspend fun <T : Any> step(stage: Stage, note: (T) -> String?, work: suspend () -> T?): T? {
            if (!stage.runs) return null
            mark(Step(stage, StepState.WORKING))
            val started = System.nanoTime()

            fun took() = (System.nanoTime() - started) / NANOS
            return try {
                val found = work()
                (found as? Reading)?.let(readings::add)
                mark(Step(stage, StepState.DONE, found?.let(note), took()))
                found
            } catch (unreadable: IOException) {
                if (stage == Stage.FINGERPRINT) throw unreadable
                val reason = unreadable.message ?: "打不开"
                readings += Unread(stage, reason)
                mark(Step(stage, StepState.FAILED, reason, took()))
                null
            }
        }

        private fun mark(step: Step) {
            steps = steps.map { if (it.stage == step.stage) step else it }
            onStep(steps)
        }

        private val Stage.runs: Boolean get() = specimen.media in media

        private fun brief(reading: Reading): String? = reading.cards.firstOrNull()?.observation

        private fun used(role: String) {
            reader.models.filter { it.role == role }.forEach { engine += "${it.purpose}：${it.file}（${it.sha256.take(SHOWN)}）" }
        }

        private fun fingerprint(): String {
            val file = specimen.file ?: return sha256(specimen.words.orEmpty().toByteArray())
            val hash = MessageDigest.getInstance("SHA-256")
            val input = context.contentResolver.openInputStream(file) ?: throw UnreadableImage("读不到这份内容，可能已经被删除")
            input.use {
                val piece = ByteArray(PIECE)
                while (true) {
                    val count = it.read(piece)
                    if (count < 0) break
                    hash.update(piece, 0, count)
                }
            }
            return hash.digest().joinToString("") { "%02x".format(it) }
        }

        private fun marks(): Reading? {
            // 屏幕取样的图是我们自己存的，里面不会有原来的标识。
            val file = specimen.file?.takeIf { specimen.sample == null } ?: return null
            return UriSource(context.contentResolver, file).use { FileMarks.read(it, specimen.arrival.original) }
        }

        /** 取出要看的画面。没有画面的内容返回空。 */
        private fun frames(): List<Frame>? {
            specimen.sample?.let { return it.frames }
            val file = specimen.file ?: return null
            return try {
                when (specimen.media) {
                    Media.IMAGE -> listOf(Frame(Images.load(context.contentResolver, file).also { takenAt = it.capturedAt }.image))
                    Media.VIDEO -> Videos.frames(context, file, FRAMES)
                    Media.AUDIO, Media.TEXT -> null
                }
            } catch (unreadable: IOException) {
                val reason = unreadable.message ?: "打不开"
                readings += Unread(Stage.PICTURE, reason)
                listOf(Stage.WORDS, Stage.PICTURE).forEach { mark(Step(it, StepState.FAILED, reason)) }
                null
            }
        }

        private suspend fun words(frames: List<Frame>): Seen? {
            specimen.words?.let { words ->
                val label = LabelReader.read(words)?.also(readings::add)
                if (LINK.containsMatchIn(words) && words.replace(LINK, "").trim().length < SHORTEST) readings += OnlyLink
                return Seen(words, null, label?.cards?.first()?.observation)
            }
            if (frames.isEmpty()) return null
            // 视频的提示通常在开头和结尾，中间再看一眼，不必每帧都认。
            val read = listOf(0, frames.size / 2, frames.lastIndex).distinct().map(frames::get)
            val screens = reader.read(read.map { it.image }, takenAt ?: LocalDateTime.now(clock))
            used("detection")
            used("recognition")
            val lines = read.zip(screens.screens).flatMap { (frame, screen) -> screen.lines.map { SeenText.of(it.text, it.box, frame.image.width, frame.image.height, frame.seconds) } }
            val label = LabelReader.read(lines)?.also(readings::add)
            val text = lines.map { it.text }.distinct().joinToString("\n")
            return Seen(text, screens, label?.cards?.first()?.observation ?: if (text.isEmpty()) "画面上没有字" else "认出 ${text.lines().size} 行字，没有这样的提示")
        }

        private suspend fun picture(frames: List<Frame>): Reading = reader.picture(frames).also { used("picture") }

        /** 视频可能没有声音，屏幕取样也可能没录到，这时返回空。 */
        private suspend fun sound(): SpokenReading? {
            val recording = if (specimen.sample != null) specimen.sample.sound else specimen.file?.let { Sounds.decode(context, it) }
            return recording?.let { reader.listen(it) }?.also { listOf("speech", "dictation-encoder", "dictation-decoder", "dictation-joiner").forEach(::used) }
        }
    }

    private class Seen(val text: String, val screens: ReadScreens?, val note: String?)

    /** 这一步没看成。如实写出来，不影响别的依据。 */
    private class Unread(stage: Stage, reason: String) : Reading {
        override val verdict: Verdict? = null
        override val cards =
            listOf(
                EvidenceCard(
                    id = "unread-${stage.name.lowercase()}",
                    basis = Basis.QUALITY,
                    observation = "「${stage.label}」这一步没做成：$reason。",
                    support = "其余几步的结果照常可用。",
                    limit = "没看成的部分有没有问题，这里说不了。",
                ),
            )
    }

    /** 画面模型是照着照片和图片训练的，给聊天界面打分没有意义，不如说清楚该看什么。 */
    private object ChatScreen : Reading {
        override val verdict: Verdict? = null
        override val cards =
            listOf(
                EvidenceCard(
                    id = "chat-screen",
                    basis = Basis.QUALITY,
                    observation = "这是一张聊天截图，看画面的模型没有给它打分。",
                    support = "能看清谁在什么时候说了什么，可以作为材料存下来。",
                    limit = "截图能改、能伪造，也看不出聊天里的图片、语音是不是 AI 做的。要看它们，请回到聊天里，把原文件分享过来。",
                ),
            )
    }

    /** 只有一个网址，内容本身还没拿到。应用不会替用户去打开它。 */
    private object OnlyLink : Reading {
        override val verdict: Verdict? = null
        override val cards =
            listOf(
                EvidenceCard(
                    id = "only-link",
                    basis = Basis.QUALITY,
                    observation = "这里只有一个链接，没有内容本身。",
                    support = "链接会记下来，通知平台和报警时用得上。",
                    limit = "LexFlow 不会自己去打开链接。请打开以后下载原文件再送检，或者放着它，下拉点「看看这个」。",
                ),
            )
    }

    private companion object {
        val LINK = Regex("""https?://[^\s\u3000-\u9fff\uff00-\uffef]+""")

        /** 除了链接，剩下的字比这还少，就当没有内容。 */
        const val SHORTEST = 8
        const val FRAMES = 6
        const val PIECE = 1 shl 16
        const val SHOWN = 8
        const val NANOS = 1_000_000L
    }
}
