package com.lexflow.pocket.desk

import com.lexflow.pocket.platform.storage.NoteStore
import kotlinx.serialization.Serializable

/**
 * 使用统计：看过几份内容、多久出结果、替用户猜的有没有猜对。
 *
 * 只有次数和用时，不含任何内容；只存在手机上，由用户自己决定要不要附在反馈里。
 */
@Serializable
data class Usage(
    val checks: Int = 0,
    val seconds: List<Int> = emptyList(),
    /** 每种猜测：用户没改的次数，和总次数。 */
    val kept: Map<String, Int> = emptyMap(),
    val guessed: Map<String, Int> = emptyMap(),
) {
    fun checked(took: Int): Usage = copy(checks = checks + 1, seconds = (seconds + took).takeLast(MOST_SECONDS))

    /** 记一次猜测：[right] 表示用户没有改。 */
    fun guess(what: String, right: Boolean): Usage =
        copy(guessed = guessed + (what to (guessed[what] ?: 0) + 1), kept = if (right) kept + (what to (kept[what] ?: 0) + 1) else kept)

    fun summary(): String {
        if (checks == 0) return "还没有记录"
        val guesses = guessed.entries.joinToString("，") { (what, total) -> "$what ${kept[what] ?: 0}/$total" }
        return listOfNotNull("看过 $checks 次内容，出结果用时中位数 ${seconds.sorted()[seconds.size / 2]} 秒", guesses.takeIf { it.isNotEmpty() }?.let { "替你猜的、你没改的：$it" }).joinToString("；")
    }

    companion object {
        const val SITUATION = "处境"
        const val STANCE = "回话的意思"
        private const val KEY = "usage"
        private const val MOST_SECONDS = 200

        suspend fun load(notes: NoteStore): Usage = notes.get(KEY, serializer()) ?: Usage()

        suspend fun update(notes: NoteStore, change: (Usage) -> Usage) = notes.put(KEY, serializer(), change(load(notes)))
    }
}
