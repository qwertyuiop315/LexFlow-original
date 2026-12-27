package com.lexflow.pocket.platform.inspect

import com.lexflow.pocket.chat.ReadScreens
import com.lexflow.pocket.inspect.model.SpokenReading
import com.lexflow.pocket.language.PloyReader
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.PloySign
import java.time.LocalDateTime

/** 一份内容鉴别完的全部结果，还没有存。 */
class Examined(
    val specimen: Specimen,
    val sha256: String,
    val inspection: Inspection,
    /** 画面上认出来的字，或者送来的文字。[told] 是其中别人说的，聊天里自己说的不算。 */
    private val seen: String?,
    private val told: String?,
    /** 录音里听出来的话。没有声音的为空。 */
    val spoken: SpokenReading?,
    val screens: ReadScreens?,
    /** 列表里显示的小图。 */
    val preview: ByteArray?,
    /** 文件自己记着的拍摄或截图时间。 */
    val takenAt: LocalDateTime?,
) {
    /** 看到的字和听到的话，存进材料里，归类、找线索都用它。 */
    val text: String? = join(seen, spoken?.text)

    /** 听写有错字，用户改好以后重新找一遍话术。卡片上写明是改过的，鉴别结论不变。 */
    fun corrected(words: String): Examined {
        val changed = (spoken ?: SpokenReading()).copy(corrected = words)
        val at = inspection.cards.indexOfFirst { it.id == EvidenceCard.SPOKEN }
        val cards = if (at < 0) inspection.cards + changed.cards else inspection.cards.take(at) + changed.cards + inspection.cards.drop(at + 1)
        return Examined(specimen, sha256, inspection.copy(cards = cards, signs = signs(told, changed)), seen, told, changed, screens, preview, takenAt)
    }

    companion object {
        /** 找骗局的话术：画面上的字和录音里的话一起看。 */
        fun signs(told: String?, spoken: SpokenReading?): List<PloySign> = join(told, spoken?.text)?.let(PloyReader::read).orEmpty()

        private fun join(vararg parts: String?): String? = parts.filterNot { it.isNullOrBlank() }.joinToString("\n").ifEmpty { null }
    }
}
