package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.inspect.Reading
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict
import kotlinx.serialization.Serializable

/** 听出来的一句话，和它在录音里的起止时间，单位秒。 */
@Serializable
data class Spoken(val from: Double, val until: Double, val text: String)

/**
 * 听写的结果。说了什么和是不是 AI 做的无关，所以不支持任何结论。
 *
 * [whole] 为假表示录音太长，只听了前面 [seconds] 秒。[corrected] 是用户改好的话，有它就以它为准。
 */
@Serializable
data class SpokenReading(val lines: List<Spoken> = emptyList(), val seconds: Double = 0.0, val whole: Boolean = true, val corrected: String? = null) : Reading {
    val text: String get() = corrected ?: lines.joinToString("\n") { it.text }

    override val verdict: Verdict? get() = null

    override val cards get() = listOf(card())

    private fun card() =
        EvidenceCard(
            id = EvidenceCard.SPOKEN,
            basis = Basis.QUALITY,
            observation =
                (if (whole) "" else "录音很长，只听了前 ${moment(seconds)}。") +
                    when {
                        text.isBlank() -> "没听出有人说普通话。"
                        corrected != null -> "里面说的话，你改过或补过：「${excerpt()}」"
                        else -> "听出来的话：「${excerpt()}」"
                    },
            support = if (text.isBlank()) "没有可以查的话。" else "可以照着这些话找骗局的套路，也能快速找到录音里要紧的那一句。",
            limit =
                "这是手机听写的，可能有错字。方言、嘈杂、同音字最容易听错，以原录音为准。手机听不出声音是不是合成的：我们测过一个公开的模型，" +
                    "真人录音大多也被它判成合成，所以没有用。",
            details = lines.map { "${moment(it.from)} ${it.text}" },
        )

    private fun excerpt(): String = text.lines().joinToString("，").let { if (it.length > SHOWN) it.take(SHOWN) + "…" else it }

    private companion object {
        /** 卡片上先放这么多字，全文在展开的细节里。 */
        const val SHOWN = 60
    }
}
