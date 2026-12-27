package com.lexflow.zuoshu.desk

import com.lexflow.zuoshu.capture.CaptureForm
import com.lexflow.zuoshu.platform.storage.NoteStore
import kotlinx.serialization.Serializable

/**
 * 使用统计：识别结果用户改没改、留一次底用了多久。
 *
 * 只有次数和用时，不含任何内容；只存在手机上，由用户自己决定要不要附在反馈里。
 */
@Serializable
data class Usage(val captures: Int = 0, val kept: Map<String, Int> = emptyMap(), val changed: Map<String, Int> = emptyMap(), val seconds: List<Int> = emptyList()) {
    /** 比较识别出来的和用户最后存下的，两边一样就算认对了。 */
    fun after(recognised: CaptureForm, saved: CaptureForm, seconds: Int): Usage {
        val pairs =
            listOf(
                "对方" to (recognised.counterpart to saved.counterpart),
                "哪类事" to (recognised.playbook.id to saved.playbook.id),
                "哪件事" to (recognised.matter to saved.matter),
                "答应什么" to (recognised.promise?.what to saved.promise?.what),
                "金额" to (recognised.amountText to saved.amountText),
                "日子" to (recognised.promise?.due to saved.promise?.due),
                "意思" to (recognised.act to saved.act),
            ).filter { (_, both) -> both.first != null || both.second != null }
        val (same, different) = pairs.partition { (_, both) -> both.first == both.second }
        return copy(captures = captures + 1, kept = kept.plusOne(same.map { it.first }), changed = changed.plusOne(different.map { it.first }), seconds = (this.seconds + seconds).takeLast(MOST_SECONDS))
    }

    fun summary(): String {
        if (captures == 0) return "还没有记录"
        val fields = (kept.keys + changed.keys).joinToString("，") { name -> "$name ${kept[name] ?: 0}/${(kept[name] ?: 0) + (changed[name] ?: 0)}" }
        return "留底 $captures 次，识别后没改的：$fields；从打开到存下用时中位数 ${seconds.sorted()[seconds.size / 2]} 秒"
    }

    private fun Map<String, Int>.plusOne(names: List<String>): Map<String, Int> = names.fold(this) { counts, name -> counts + (name to (counts[name] ?: 0) + 1) }

    companion object {
        private const val KEY = "usage"
        private const val MOST_SECONDS = 200

        suspend fun load(notes: NoteStore): Usage = notes.get(KEY, serializer()) ?: Usage()

        suspend fun update(notes: NoteStore, change: (Usage) -> Usage) = notes.put(KEY, serializer(), change(load(notes)))
    }
}
