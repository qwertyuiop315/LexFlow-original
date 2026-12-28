package com.lexflow.pocket.chat

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.model.ChatMessage
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.ocr.Paragraphs
import com.lexflow.pocket.ocr.TextLine
import com.lexflow.pocket.ocr.TextReader
import java.time.LocalDateTime

/** 一张截图读出的全部内容。[lines] 留着打码时定位号码。 */
data class ReadScreen(val lines: List<TextLine>, val text: String)

data class ReadScreens(val screens: List<ReadScreen>, val stitched: Stitched) {
    /** 认出了左右两边的气泡，才算是聊天；订单、合同这类截图只有文字。 */
    val isChat: Boolean get() = messages.isNotEmpty()

    private val messages get() = stitched.transcript.messages.filter { it.speaker != Speaker.SYSTEM }

    /** 全部文字，一段一行。聊天按消息分，别的按版面把折下来的行接回去。 */
    val text: String get() = passages { true }

    /** 别人说的话。聊天里自己说的不算，不是聊天的全都算。 */
    val told: String get() = passages { it.speaker == Speaker.OTHER }

    private fun passages(wanted: (ChatMessage) -> Boolean): String =
        (if (isChat) messages.filter(wanted).map { it.text } else screens.flatMap { Paragraphs.of(it.lines) }).distinct().joinToString("\n")
}

/** 从图片到对话的完整流程：认字、还原版面、拼接。手机和测评工具用的是同一份。 */
class ScreenshotReader(private val reader: TextReader, private val layout: ChatLayoutReader = ChatLayoutReader()) {
    /** [onRead] 在每读完一张时调用，用来显示进度。 */
    fun read(images: List<RgbImage>, capturedAt: LocalDateTime, onRead: (Int) -> Unit = {}): ReadScreens {
        val screens = mutableListOf<ReadScreen>()
        val parts =
            images.mapIndexed { index, image ->
                val lines = reader.read(image)
                screens += ReadScreen(lines, lines.joinToString("\n") { it.text })
                layout.read(image, lines, capturedAt, index).also { onRead(index + 1) }
            }
        return ReadScreens(screens, TranscriptStitcher.stitch(parts))
    }
}
