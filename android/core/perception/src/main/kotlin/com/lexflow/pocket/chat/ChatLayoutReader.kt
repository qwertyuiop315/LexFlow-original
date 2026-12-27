package com.lexflow.pocket.chat

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.image.colorDistance
import com.lexflow.pocket.model.Box
import com.lexflow.pocket.model.ChatMessage
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.Transcript
import com.lexflow.pocket.ocr.TextLine
import java.time.LocalDateTime
import kotlin.math.abs

/**
 * 把聊天截图里的文字行还原成「谁、什么时候、说了什么」。
 *
 * 不依赖某个应用的固定坐标，只用几条各家都遵守的习惯：自己的话靠右、对方的话靠左、
 * 两边气泡颜色不同、时间居中且没有气泡、群昵称在左侧气泡上方。
 */
class ChatLayoutReader {
    fun read(image: RgbImage, lines: List<TextLine>, capturedAt: LocalDateTime, imageIndex: Int = 0): Transcript {
        val backdrop = Backdrop(image)
        val rows = backdrop.conversationRows()
        val screenHeight = minOf(image.height, (image.width * TYPICAL_ASPECT).toInt())
        val status = statusBar(lines, image.width, screenHeight)
        val header = header(lines, status, rows, image.width, screenHeight)
        val body = lines.filter { it.box.centerY.toInt() in rows && it !in status && it !in header && !cutOff(it, rows, lines) }
        val placed = joinRows(body.map { Placed(it, backdrop.around(it.box)) })
        val footerTop = placed.filter { PLACEHOLDER.matches(it.line.text) && it.line.box.top > rows.last - screenHeight / 5 }
            .minOfOrNull { it.line.box.top } ?: Int.MAX_VALUE
        val (bubbled, plain) = placed.filter { it.line.box.top < footerTop }.partition { !backdrop.isPage(it.color) }
        val bubbles = groupIntoBubbles(bubbled, backdrop).takeIf { backdrop.plainEdges && looksLikeChat(it, image.width) }.orEmpty()
        val sides = SideJudge(image.width).judge(bubbles)
        val names = plain.filter { !isCentred(it.line.box, image.width) }

        val title = header.maxByOrNull { it.box.height }?.text
        val group = title?.let(GROUP_TITLE::find)
        val messages =
            bubbles.map { bubble ->
                val speaker = sides.getValue(bubble)
                bubble.box.top to
                    ChatMessage(
                        speaker = speaker,
                        text = bubble.text(),
                        name = names.takeIf { speaker == Speaker.OTHER }?.let { nameAbove(bubble, it) },
                        imageIndex = imageIndex,
                        box = bubble.box,
                        confidence = bubble.lines.minOf { it.confidence },
                    )
            }
        val notices =
            plain.filter { isCentred(it.line.box, image.width) }.map { (line, _) ->
                line.box.top to
                    ChatMessage(
                        speaker = Speaker.SYSTEM,
                        text = line.text,
                        time = TimeLabel.parse(line.text, capturedAt),
                        imageIndex = imageIndex,
                        box = line.box,
                        confidence = line.confidence,
                    )
            }
        return Transcript(
            title = group?.groupValues?.get(1)?.trim() ?: title,
            messages = withTimes((messages + notices).sortedBy { it.first }.map { it.second }),
            capturedAt = capturedAt,
            group = group != null || messages.any { it.second.name != null },
        )
    }

    /** 气泡总有一侧要让出头像或对方的位置；合同、订单里的文字块两侧都贴着边。 */
    private fun looksLikeChat(bubbles: List<Bubble>, width: Int): Boolean {
        fun size(some: List<Bubble>) = some.sumOf { bubble -> bubble.lines.sumOf { it.text.length } }
        val speech = bubbles.filter { maxOf(it.left, width - it.right) >= width * SPEECH_MARGIN }
        return size(speech) * 2 >= size(bubbles)
    }

    /** 时间条只管它下面的消息；紧跟着的第一条最准，后面的只知道「不早于」。 */
    private fun withTimes(messages: List<ChatMessage>): List<ChatMessage> {
        var current: LocalDateTime? = null
        var fresh = false
        return messages.mapNotNull { message ->
            when {
                message.speaker != Speaker.SYSTEM -> message.copy(time = current, timeInferred = !fresh).also { fresh = false }
                message.time != null -> {
                    current = message.time
                    fresh = true
                    null
                }
                else -> message.copy(time = current, timeInferred = true)
            }
        }
    }

    private fun statusBar(lines: List<TextLine>, width: Int, screenHeight: Int): List<TextLine> {
        val band = lines.filter { it.box.centerY < screenHeight * STATUS_BAR_SHARE }
        val clock = band.any { STATUS_CLOCK.containsMatchIn(it.text) && !isCentred(it.box, width) }
        return if (clock) band else emptyList()
    }

    private fun header(lines: List<TextLine>, status: List<TextLine>, rows: IntRange, width: Int, screenHeight: Int): List<TextLine> {
        val from = status.maxOfOrNull { it.box.bottom } ?: 0
        val until = if (rows.first > 0) rows.first else if (status.isEmpty()) 0 else from + (screenHeight * HEADER_SHARE).toInt()
        return lines.filter { it !in status && it.box.centerY < until && it.box.centerY >= from && it.box.width < width * 0.8 }
    }

    /** 滚动到一半时，边上的气泡会被切掉半行，这种字认不准，不用。 */
    private fun cutOff(line: TextLine, rows: IntRange, all: List<TextLine>): Boolean {
        val touching = line.box.top <= rows.first + 2 || line.box.bottom >= rows.last - 2
        val usual = all.map { it.box.height }.sorted()[all.size / 2]
        return touching && line.box.height < usual * 0.75
    }

    /** 一行里空得开的字（如「（一）」后面）会被检测成两块，同一高度、同一底色、离得近的接回一行。 */
    private fun joinRows(lines: List<Placed>): List<Placed> {
        val rows = mutableListOf<Placed>()
        lines.sortedBy { it.line.box.left }.forEach { placed ->
            val box = placed.line.box
            val home =
                rows.indexOfFirst { (line, color) ->
                    val other = line.box
                    val shared = minOf(other.bottom, box.bottom) - maxOf(other.top, box.top)
                    val gap = box.left - other.right
                    shared > minOf(other.height, box.height) * 0.6 && gap < maxOf(other.height, box.height) * 1.5 &&
                        colorDistance(color, placed.color) <= SAME_BUBBLE
                }
            if (home < 0) rows += placed else rows[home] = rows[home].copy(line = rows[home].line.joined(placed.line))
        }
        return rows.sortedBy { it.line.box.top }
    }

    private fun groupIntoBubbles(lines: List<Placed>, backdrop: Backdrop): List<Bubble> {
        val bubbles = mutableListOf<Bubble>()
        lines.forEach { placed ->
            val box = placed.line.box
            val home =
                bubbles.lastOrNull { bubble ->
                    val last = bubble.lines.last().box
                    val overlaps = minOf(last.right, box.right) > maxOf(last.left, box.left)
                    val near = box.top - last.bottom < maxOf(last.height, box.height) * 2
                    // 在气泡左边框和文字之间竖着看，两行之间没有露出页面底色，就是同一个气泡。
                    val x = (bubble.left + minOf(last.left, box.left)) / 2
                    colorDistance(bubble.color, placed.color) <= SAME_BUBBLE && overlaps && near &&
                        backdrop.continuous(x, last.centerY.toInt(), box.centerY.toInt(), bubble.color)
                }
            if (home != null) {
                home.add(placed.line)
            } else {
                val extent = backdrop.horizontalExtent(box, placed.color)
                bubbles += Bubble(placed.color, extent.first, extent.last, mutableListOf(placed.line))
            }
        }
        return bubbles
    }

    private fun nameAbove(bubble: Bubble, names: List<Placed>): String? {
        val first = bubble.lines.first().box
        return names
            .filter { it.line.box.bottom <= first.top + first.height / 4 && first.top - it.line.box.bottom < first.height * 1.6 }
            .filter { abs(it.line.box.left - bubble.left) < first.height * 1.5 }
            .maxByOrNull { it.line.box.top }?.line?.text
    }

    private fun isCentred(box: Box, width: Int) = abs(box.centerX - width / 2f) < width * 0.07f

    private data class Placed(val line: TextLine, val color: Int)

    private companion object {
        const val TYPICAL_ASPECT = 2.2
        const val STATUS_BAR_SHARE = 0.05
        const val HEADER_SHARE = 0.075
        const val SAME_BUBBLE = 12
        const val SPEECH_MARGIN = 0.12
        val STATUS_CLOCK = Regex("""^\D{0,2}([01]?\d|2[0-3])[:：]\d{2}""")
        val GROUP_TITLE = Regex("""^(.+?)\s*[(（]\s*\d{1,3}\s*[)）]$""")
        val PLACEHOLDER = Regex("""^(?:发(?:消息|信息|送消息)|请?输入.{0,6}|按住.{0,3}说话|说点什么|信息|短信|文字信息|[iI]?Message|想说点什么)[.…·。]*$""")
    }
}

/** 一个气泡，以及落在里面的文字行。 */
internal class Bubble(val color: Int, val left: Int, val right: Int, val lines: MutableList<TextLine>) {
    var box: Box = lines.first().box
        private set

    fun add(line: TextLine) {
        lines += line
        box = box.union(line.box)
    }

    /** 自动折行的几行直接相连；明显没写满就换行的，保留换行。 */
    fun text(): String {
        val widest = lines.maxOf { it.box.right }
        return buildString {
            lines.forEachIndexed { index, line ->
                append(line.text)
                val next = lines.getOrNull(index + 1) ?: return@forEachIndexed
                append(if (wraps(line, next, widest - line.box.right)) glue(line.text, next.text) else "\n")
            }
        }
    }

    /** 写满了，或者剩下的地方放不下后面那个词、那串号码，都是自动折行。 */
    private fun wraps(line: TextLine, next: TextLine, room: Int): Boolean {
        if (room < line.box.height * 1.6) return true
        val word = next.text.takeWhile(::printable)
        return word.isNotEmpty() && box.width > line.box.height * WRAPS_FROM && room < next.boxOf(0, word.length).width
    }

    /** 英文单词之间、四位一组的卡号之间补上空格。邮箱、网址和账号不能补，补了就断成两截，脱敏时也认不出来。 */
    private fun glue(before: String, after: String): String {
        if (after.first().isDigit() && GROUPED_DIGITS.containsMatchIn(before)) return " "
        if (!before.last().isLatin() || !(after.first().isLatin() || after.first().isDigit())) return ""
        return if (UNBROKEN.containsMatchIn(before.takeLastWhile(::printable) + after.takeWhile(::printable))) "" else " "
    }

    private fun Char.isLatin() = this in 'a'..'z' || this in 'A'..'Z'

    private fun printable(char: Char) = char.code in 33..126

    private companion object {
        /** 会自动折行的气泡，一行至少有这么多个字宽。 */
        const val WRAPS_FROM = 8
        val GROUPED_DIGITS = Regex("""\d \d{4}$""")
        val UNBROKEN = Regex("""[@_]|://|www\.""")
    }
}

/**
 * 判断每个气泡是谁的。
 *
 * 长消息几乎占满整行，单看左右留白分不清。但同一方的气泡颜色相同，
 * 让同色气泡一起投票，短消息就能带着长消息一起判对。
 */
internal class SideJudge(private val width: Int) {
    fun judge(bubbles: List<Bubble>): Map<Bubble, Speaker> {
        val groups = mutableListOf<MutableList<Bubble>>()
        bubbles.forEach { bubble ->
            val home = groups.firstOrNull { colorDistance(it.first().color, bubble.color) <= SAME_SIDE }
            if (home != null) home += bubble else groups += mutableListOf(bubble)
        }
        return groups.flatMap { group ->
            val leans = group.map(::lean)
            // 两边用同一种颜色的应用，只能逐个判断。
            val shared = leans.any { it > CLEAR } && leans.any { it < -CLEAR }
            val together = leans.sum()
            group.mapIndexed { index, bubble -> bubble to side(if (shared) leans[index] else together) }
        }.toMap()
    }

    /** 正数表示靠右，负数表示靠左。 */
    private fun lean(bubble: Bubble): Float = (bubble.left - (width - bubble.right)).toFloat() / width

    private fun side(lean: Float): Speaker = if (lean > 0) Speaker.ME else Speaker.OTHER

    private companion object {
        const val SAME_SIDE = 16
        const val CLEAR = 0.2f
    }
}
