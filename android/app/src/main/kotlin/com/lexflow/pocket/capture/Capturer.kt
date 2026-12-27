package com.lexflow.pocket.capture

import android.content.ContentResolver
import com.lexflow.pocket.desk.Desk
import com.lexflow.pocket.desk.monthDay
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.EvidenceSlot
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.language.ChatText
import com.lexflow.pocket.language.ChatTextReader
import com.lexflow.pocket.language.Reading
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.EvidenceSorter
import com.lexflow.pocket.matter.Intake
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterGuess
import com.lexflow.pocket.matter.PlacementGuess
import com.lexflow.pocket.matter.Proposal
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.Transcript
import com.lexflow.pocket.platform.reading.Images
import com.lexflow.pocket.platform.reading.LoadedImage
import com.lexflow.pocket.platform.reading.OnDeviceReader
import com.lexflow.pocket.platform.reading.UnreadableImage
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.platform.storage.SettingsStore
import java.time.Clock
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** 一张图和从里面认出的文字。[image] 用来在界面上标出原话的位置。 */
class Picture(val name: String, val original: ByteArray, val image: RgbImage, val text: String)

/** 读完的结果。[chat] 为假表示不像聊天，可以当成合同、转账记录这类材料存。 */
class Captured(
    val reading: Reading,
    val proposal: Proposal,
    val chat: Boolean,
    val pictures: List<Picture>,
    /** 这份材料能说明什么，由高到低。 */
    val placements: List<PlacementGuess>,
    val capturedAt: LocalDateTime,
    val from: String?,
) {
    val kind: EvidenceKind get() = if (pictures.isEmpty()) EvidenceKind.NOTE else EvidenceKind.SCREENSHOT
    val text: String get() = pictures.joinToString("\n") { it.text }.ifEmpty { proposal.transcript.messages.joinToString("\n") { it.text } }
}

/** 需要用户先指出哪个昵称是自己。 */
class NeedsMyName(val names: List<String>) : Exception()

/** 从一张截图或一段文字，到一份等用户确认的留底。全程在手机上完成。 */
class Capturer(
    private val resolver: ContentResolver,
    private val reader: OnDeviceReader,
    private val desk: Desk,
    private val files: EvidenceFiles,
    private val settings: SettingsStore,
    private val clock: Clock,
) {
    suspend fun read(incoming: Incoming, onRead: (done: Int, total: Int) -> Unit): Captured {
        val archive = incoming.archive?.let { uri -> withContext(Dispatchers.IO) { resolver.openInputStream(uri)?.use(ChatArchive::read) } ?: throw UnreadableImage("读不到这个文件") }
        val words = archive?.text ?: incoming.words
        val loaded =
            withContext(Dispatchers.IO) {
                archive?.pictures?.map { (name, content) -> LoadedImage(name, content, Images.decode(content), null) } ?: incoming.pictures.map { Images.load(resolver, it) }
            }
        return if (words != null) fromWords(words, loaded, incoming) else fromPictures(loaded, incoming, onRead)
    }

    private suspend fun fromPictures(loaded: List<LoadedImage>, incoming: Incoming, onRead: (Int, Int) -> Unit): Captured {
        onRead(0, loaded.size)
        val capturedAt = loaded.firstNotNullOfOrNull { it.capturedAt } ?: LocalDateTime.now(clock)
        val screens = reader.read(loaded.map { it.image }, capturedAt) { onRead(it, loaded.size) }
        val pictures = loaded.zip(screens.screens) { image, screen -> Picture(image.name, image.original, image.image, screen.text) }
        if (pictures.all { it.text.isBlank() }) throw UnreadableImage("这张图里没有认出文字")
        return propose(screens.stitched.transcript, screens.isChat, pictures, capturedAt, incoming)
    }

    private suspend fun fromWords(words: String, loaded: List<LoadedImage>, incoming: Incoming): Captured {
        val chat = ChatTextReader.read(words)
        if (chat.lines.isEmpty()) throw UnreadableImage("没有读到文字")
        val now = LocalDateTime.now(clock)
        return propose(chat.transcript(myName(chat), now), true, loaded.map { Picture(it.name, it.original, it.image, "") }, now, incoming)
    }

    private suspend fun myName(chat: ChatText): String? {
        if (chat.names.size < 2) return null
        return chat.names.find { it in settings.current().myNames } ?: throw NeedsMyName(chat.names)
    }

    private suspend fun propose(transcript: Transcript, chat: Boolean, pictures: List<Picture>, capturedAt: LocalDateTime, incoming: Incoming): Captured {
        val open = desk.matters().filter { it.outcome == null }
        val pointed = open.find { it.id == incoming.matter }
        val reading = reader.understand(transcript, pointed?.title)
        val proposal =
            reader.compare { likeness ->
                val intake = Intake(desk.pack, likeness)
                if (pointed == null) intake.propose(reading, transcript, open) else intake.proposeFor(reading, transcript, chosen(pointed))
            }
        return placed(Captured(reading, proposal, chat, pictures, emptyList(), capturedAt, incoming.from))
    }

    /** 用户说这是另一件事的后续，或者应该另起一件，按新的归属重看一遍。 */
    suspend fun reassign(captured: Captured, matter: Matter?): Captured {
        val proposal = reader.compare { likeness -> Intake(desk.pack, likeness).proposeFor(captured.reading, captured.proposal.transcript, matter?.let(::chosen)) }
        return placed(captured.with(proposal))
    }

    /** 换了事情的类别，能说明的东西也不一样了。头一次记下的答应归到「当时怎么说的」，后来的回复按提到的词猜。 */
    suspend fun placements(captured: Captured, playbook: Playbook): List<PlacementGuess> {
        val promised = captured.proposal.continues == null && captured.proposal.promises.any { it.by == Speaker.OTHER }
        return reader.compare { likeness -> EvidenceSorter(likeness).guess(playbook, captured.kind, captured.text, promised) }
    }

    private suspend fun placed(captured: Captured): Captured = captured.with(captured.proposal, placements(captured, captured.proposal.playbook))

    private fun Captured.with(proposal: Proposal, placements: List<PlacementGuess> = emptyList()) = Captured(reading, proposal, chat, pictures, placements, capturedAt, from)

    private fun chosen(matter: Matter) = MatterGuess(matter, 1f, listOf("你选的这件事"))

    /** 把原图加密存好，返回对应的材料记录。文字来源的存成文字材料。[slot] 是放进拼图的那一格，不是聊天时用它的名字。 */
    suspend fun keep(captured: Captured, counterpart: String, slot: EvidenceSlot?): List<Evidence> =
        withContext(Dispatchers.IO) {
            val day = monthDay(captured.capturedAt.toLocalDate(), desk.today)
            val title = if (captured.chat) "和${counterpart}的聊天（$day）" else "${slot?.title ?: "截图"}（$day）"
            if (captured.pictures.isEmpty()) {
                listOf(evidence(title, captured, captured.text, files.save(captured.text.toByteArray())))
            } else {
                captured.pictures.mapIndexed { index, picture ->
                    val name = if (captured.pictures.size > 1) "$title ${index + 1}" else title
                    evidence(name, captured, picture.text, files.save(picture.original))
                }
            }
        }

    private fun evidence(title: String, captured: Captured, text: String, digest: String) =
        Evidence(
            id = UUID.randomUUID().toString(),
            title = title,
            kind = captured.kind,
            origin = captured.from?.let { "从$it 分享" } ?: "用户选择",
            sha256 = digest,
            file = digest,
            text = text,
            happenedAt = captured.capturedAt,
        )

    /** 直接往某件事里加一份材料，如合同照片。 */
    suspend fun attach(matter: Matter, slot: EvidenceSlot, incoming: Incoming): List<Evidence> =
        keep(read(incoming.copy(matter = matter.id)) { _, _ -> }, matter.counterpart, slot)
}
