package com.lexflow.zuoshu.language

import com.lexflow.zuoshu.model.ChatMessage
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.model.Transcript
import java.time.DateTimeException
import java.time.LocalDateTime

/** 读出的一段聊天文字。[names] 里哪个是自己，要由用户指出来。 */
data class ChatText(val lines: List<Line>, val names: List<String>) {
    data class Line(val name: String?, val time: LocalDateTime?, val text: String)

    /** [me] 为空时，全部当作对方说的。 */
    fun transcript(me: String?, capturedAt: LocalDateTime): Transcript =
        Transcript(
            title = names.filter { it != me }.takeIf { it.size == 1 }?.single(),
            messages = lines.map { ChatMessage(if (it.name != null && it.name == me) Speaker.ME else Speaker.OTHER, it.text, it.name, it.time) },
            capturedAt = capturedAt,
            group = names.size > 2,
        )
}

/**
 * 把粘贴或导出的聊天文字还原成一条条消息。
 *
 * 各家应用复制出来的格式不一样，常见的有「昵称 时间」换行接内容、「时间 昵称：内容」、
 * 「昵称：内容」几种。认不出格式时，整段当作对方说的一句话，不强行拆分。
 */
object ChatTextReader {
    private const val DATE_TIME = """\d{2,4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?[ T]+\d{1,2}[:：]\d{2}(?:[:：]\d{2})?"""
    private const val NAME = """[^\s:：\[\]，。！？,!?][^:：\[\]，。！？,!?\n]{0,23}"""
    private val TIME_FIRST = Regex("""^\[?($DATE_TIME)]?\s*($NAME?)\s*(?:[:：]\s*(.*))?$""")
    private val NAME_FIRST = Regex("""^($NAME?)[\s(（]+($DATE_TIME)[)）]?\s*[:：]?\s*$""")
    private val NAME_ONLY = Regex("""^($NAME)[:：]\s*(.*)$""")
    private val NUMBERS = Regex("""\d+""")

    private class Heading(val name: String?, val time: LocalDateTime?, val rest: String)

    fun read(text: String): ChatText {
        val rows = text.lines().map(String::trim)
        // 「昵称：」这种写法和正文里的「注意：」长得一样，同一个名字反复出现才当作说话人。
        val repeated = rows.mapNotNull { NAME_ONLY.find(it)?.groupValues?.get(1) }.groupingBy { it }.eachCount().filterValues { it > 1 }.keys
        val lines = mutableListOf<ChatText.Line>()
        rows.forEach { row ->
            val heading = timed(row) ?: NAME_ONLY.find(row)?.takeIf { it.groupValues[1] in repeated }?.let { Heading(it.groupValues[1], null, it.groupValues[2]) }
            when {
                heading != null -> lines += ChatText.Line(heading.name, heading.time, heading.rest)
                row.isEmpty() -> Unit
                lines.isEmpty() -> lines += ChatText.Line(null, null, row)
                else -> lines += lines.removeAt(lines.lastIndex).let { it.copy(text = listOf(it.text, row).filter(String::isNotEmpty).joinToString("\n")) }
            }
        }
        val kept = lines.filter { it.text.isNotBlank() }
        return ChatText(kept, kept.mapNotNull { it.name }.distinct())
    }

    private fun timed(row: String): Heading? {
        NAME_FIRST.find(row)?.let { match -> time(match.groupValues[2])?.let { return Heading(match.groupValues[1].trim(), it, "") } }
        val match = TIME_FIRST.find(row) ?: return null
        return time(match.groupValues[1])?.let { Heading(match.groupValues[2].trim().ifEmpty { null }, it, match.groupValues[3]) }
    }

    private fun time(text: String): LocalDateTime? {
        val parts = NUMBERS.findAll(text).map { it.value.toInt() }.toList()
        val year = if (parts[0] < CENTURY) parts[0] + 2000 else parts[0]
        return try {
            LocalDateTime.of(year, parts[1], parts[2], parts[3], parts[4], parts.getOrElse(5) { 0 })
        } catch (_: DateTimeException) {
            null
        }
    }

    private const val CENTURY = 100
}
