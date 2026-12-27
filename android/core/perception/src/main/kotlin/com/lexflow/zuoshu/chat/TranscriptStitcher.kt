package com.lexflow.zuoshu.chat

import com.lexflow.zuoshu.language.TextSimilarity
import com.lexflow.zuoshu.model.ChatMessage
import com.lexflow.zuoshu.model.Transcript
import java.time.LocalDateTime

/** 拼接结果。[order] 是图片的先后顺序，[unlinked] 是和前一张接不上的图片。 */
data class Stitched(val transcript: Transcript, val order: List<Int>, val unlinked: List<Int>)

/**
 * 把几张连续的聊天截图拼成一段完整的对话。
 *
 * 连着截图时，相邻两张总有几条消息是重复的。先用重复的消息判断先后
 * （相册里选图的顺序不一定对），再去重。接不上的会标出来，提醒用户可能漏截了一段。
 */
object TranscriptStitcher {
    fun stitch(parts: List<Transcript>): Stitched {
        require(parts.isNotEmpty()) { "至少要有一张截图" }
        val order = order(parts)
        val unlinked = mutableListOf<Int>()
        val messages = parts[order.first()].messages.toMutableList()
        order.zipWithNext().forEach { (before, after) ->
            val next = parts[after].messages
            val shared = overlap(parts[before].messages, next)
            if (shared == 0) unlinked += after
            repeat(shared) { index -> mergeRepeated(messages, messages.size - shared + index, next[index]) }
            messages += next.drop(shared)
        }
        val transcript =
            Transcript(
                title = order.firstNotNullOfOrNull { parts[it].title },
                messages = carryTimes(messages),
                capturedAt = parts.maxOf { it.capturedAt },
                group = parts.any { it.group },
            )
        return Stitched(transcript, order, unlinked)
    }

    /** 从没有「前一张」的图开始，每次接上重复最多的那张；没有线索时保持用户选的顺序。 */
    private fun order(parts: List<Transcript>): List<Int> {
        if (parts.size < 2) return parts.indices.toList()
        val links = parts.indices.map { a -> parts.indices.map { b -> if (a == b) 0 else overlap(parts[a].messages, parts[b].messages) } }
        val rest = parts.indices.toMutableList()
        val result = mutableListOf<Int>()
        while (rest.isNotEmpty()) {
            var current: Int? = rest.firstOrNull { candidate -> rest.none { links[it][candidate] > 0 } } ?: rest.first()
            while (current != null) {
                result += current
                rest -= current
                val row = links[current]
                current = rest.filter { row[it] > 0 }.maxByOrNull { row[it] }
            }
        }
        return result
    }

    /** [before] 末尾和 [after] 开头最多有几条是同样的消息。 */
    internal fun overlap(before: List<ChatMessage>, after: List<ChatMessage>): Int {
        for (length in minOf(before.size, after.size) downTo 1) {
            val pairs = before.takeLast(length).zip(after.take(length))
            val alike = pairs.withIndex().all { (index, pair) -> same(pair.first, pair.second, atEdge = index == 0 || index == length - 1) }
            // 只重复一条「好的」说明不了什么，至少要有几个字的实际内容。
            if (alike && pairs.sumOf { TextSimilarity.normalized(it.first.text).length } >= MINIMUM_EVIDENCE) return length
        }
        return 0
    }

    private fun same(first: ChatMessage, second: ChatMessage, atEdge: Boolean): Boolean {
        if (first.speaker != second.speaker) return false
        if (TextSimilarity.similarity(first.text, second.text) >= SAME_MESSAGE) return true
        // 屏幕边上的消息可能只露出一半，一方包含另一方也算同一条。
        val a = TextSimilarity.normalized(first.text)
        val b = TextSimilarity.normalized(second.text)
        val shorter = minOf(a.length, b.length)
        return atEdge && shorter >= PARTIAL_LENGTH && (a.endsWith(b) || b.endsWith(a) || a.startsWith(b) || b.startsWith(a))
    }

    /** 同一条消息在两张图里都有时，留文字更完整、认得更准、时间更确定的那份。 */
    private fun mergeRepeated(messages: MutableList<ChatMessage>, at: Int, other: ChatMessage) {
        val current = messages[at]
        val better = if (other.text.length > current.text.length + 1 || other.confidence > current.confidence + 0.05f) other else current
        val timed = listOf(current, other).filter { it.time != null }.minByOrNull { it.timeInferred }
        messages[at] = better.copy(time = timed?.time, timeInferred = timed?.timeInferred ?: true)
    }

    /** 第二张图开头没有时间条时，沿用前一张最后的时间。 */
    private fun carryTimes(messages: List<ChatMessage>): List<ChatMessage> {
        var last: LocalDateTime? = null
        return messages.map { message ->
            if (message.time != null) {
                last = message.time
                message
            } else {
                message.copy(time = last, timeInferred = true)
            }
        }
    }

    private const val SAME_MESSAGE = 0.8f
    private const val MINIMUM_EVIDENCE = 6
    private const val PARTIAL_LENGTH = 4
}
