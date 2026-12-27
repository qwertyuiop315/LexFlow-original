package com.lexflow.zuoshu.chat

import com.lexflow.zuoshu.image.RgbImage
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.ocr.TextLine
import com.lexflow.zuoshu.ocr.TextReader
import java.time.LocalDateTime

/** 一张截图读出的全部内容。[lines] 留着打码时定位号码。 */
data class ReadScreen(val lines: List<TextLine>, val text: String)

data class ReadScreens(val screens: List<ReadScreen>, val stitched: Stitched) {
    /** 认出了左右两边的气泡，才算是聊天；订单、合同这类截图只有文字。 */
    val isChat: Boolean get() = stitched.transcript.messages.any { it.speaker != Speaker.SYSTEM }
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
