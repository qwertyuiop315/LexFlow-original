package com.lexflow.pocket.check

import android.content.ContentResolver
import com.lexflow.pocket.chat.ReadScreens
import com.lexflow.pocket.desk.monthDay
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.Intake
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.PloySign
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.platform.inspect.Examined
import com.lexflow.pocket.platform.reading.openStream
import com.lexflow.pocket.platform.storage.EvidenceFiles
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** 把看完的内容写成一份材料，原文件和小图加密存好。 */
class Keeper(private val resolver: ContentResolver, private val files: EvidenceFiles) {
    /** 还没存文件，先看它像哪类事、属于哪件事时用。 */
    fun describe(examined: Examined, from: String?, heard: Set<Ploy>, now: LocalDateTime): Evidence {
        val specimen = examined.specimen
        val chat = examined.screens?.takeIf(ReadScreens::isChat)
        val origin = from ?: "手机"
        val at = examined.takenAt ?: now
        return Evidence(
            id = UUID.randomUUID().toString(),
            title = chat?.let { chatTitle(it, at, now.toLocalDate()) } ?: Intake.title(examined.inspection, origin, examined.text.takeIf { specimen.media == Media.TEXT }),
            kind = kindOf(specimen.media, specimen.arrival, chat != null),
            origin = from?.let { "从$it 分享来的" } ?: specimen.arrival.label,
            arrival = specimen.arrival,
            sha256 = examined.sha256,
            text = examined.text,
            people = chat?.stitched?.transcript?.run { listOfNotNull(title) + messages.mapNotNull { it.name } }.orEmpty().distinct(),
            happenedAt = examined.takenAt,
            inspection = examined.inspection.copy(signs = examined.inspection.signs + heard.map { PloySign(it, HEARD) }),
        )
    }

    /** 太大的文件不存，只留指纹，请用户自己保存好原文件。 */
    suspend fun keep(evidence: Evidence, examined: Examined): Evidence =
        withContext(Dispatchers.IO) {
            val specimen = examined.specimen
            val digest = examined.sha256
            val file =
                when {
                    specimen.words != null -> files.save(specimen.words.orEmpty().toByteArray())
                    specimen.sample != null -> files.save(checkNotNull(specimen.sample).picture)
                    specimen.bytes > LARGEST -> null
                    else -> openStream(resolver, checkNotNull(specimen.file)).use { files.save(it, digest) }
                }
            evidence.copy(file = file, preview = examined.preview?.let { files.save(it) })
        }

    private fun chatTitle(chat: ReadScreens, at: LocalDateTime, today: Day): String {
        val day = monthDay(at.toLocalDate(), today)
        return chat.stitched.transcript.title?.let { "和${it}的聊天（$day）" } ?: "聊天记录（$day）"
    }

    private fun kindOf(media: Media, arrival: Arrival, chat: Boolean): EvidenceKind =
        when {
            chat || arrival == Arrival.SCREENSHOT || arrival == Arrival.SCREEN -> EvidenceKind.SCREENSHOT
            media == Media.IMAGE -> EvidenceKind.PHOTO
            media == Media.VIDEO -> EvidenceKind.VIDEO
            media == Media.AUDIO -> EvidenceKind.AUDIO
            else -> EvidenceKind.NOTE
        }

    companion object {
        const val HEARD = "你听到或看到的"
        const val LARGEST = 300L * 1024 * 1024

        /** 对方最近说的话：聊天截图取末尾对方的几条，文字就是全文。看不出来的返回空。 */
        fun lastWords(examined: Examined): String? {
            examined.specimen.words?.let { return it.trim() }
            val messages = examined.screens?.takeIf { it.isChat }?.stitched?.transcript?.messages.orEmpty().filter { it.speaker != Speaker.SYSTEM }
            val last = messages.dropLastWhile { it.speaker == Speaker.ME }.takeLastWhile { it.speaker == Speaker.OTHER }
            return last.joinToString("\n") { it.text }.ifBlank { null }
        }
    }
}
