package com.lexflow.pocket.matter

import com.lexflow.pocket.language.AmountParser
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.TextSimilarity

/** 新内容可能属于哪件已有的事，以及为什么这么看。 */
data class MatterGuess(val matter: Matter, val score: Float, val reasons: List<String>)

/** 新分享进来的截图多半是老事情的后续。先认出是哪件，用户就不用再从列表里找。 */
class MatterMatcher(private val likeness: Likeness) {
    fun guess(chatTitle: String?, messages: List<String>, matters: List<Matter>): MatterGuess? =
        matters.filter { it.outcome == null }.map { compare(chatTitle, messages, it) }.filter { it.score >= ENOUGH }.maxByOrNull { it.score }

    private fun compare(chatTitle: String?, messages: List<String>, matter: Matter): MatterGuess {
        val signals = mutableListOf<Pair<Float, String>>()
        if (chatTitle != null && samePerson(chatTitle, matter.counterpart)) signals += SAME_PERSON to "都是和「${matter.counterpart}」的聊天"
        val amounts = messages.flatMap(AmountParser::parse).map { it.money }
        listOfNotNull(matter.outstanding, matter.amount).firstOrNull { it in amounts }?.let { signals += SAME_AMOUNT to "都提到了 $it" }
        if (messages.any { matter.title in it }) {
            signals += SAME_SUBJECT to "都在说「${matter.title}」"
        } else if (messages.any { likeness.between(it, matter.promise?.quote ?: matter.title) >= CLOSE }) {
            signals += SAME_SUBJECT to "说的事情很接近"
        }
        return MatterGuess(matter, signals.sumOf { it.first.toDouble() }.toFloat(), signals.map { it.second })
    }

    private fun samePerson(title: String, counterpart: String): Boolean {
        val a = TextSimilarity.normalized(title)
        val b = TextSimilarity.normalized(counterpart)
        return a.length >= 2 && b.length >= 2 && (a in b || b in a)
    }

    private companion object {
        const val SAME_PERSON = 0.6f
        const val SAME_AMOUNT = 0.3f
        const val SAME_SUBJECT = 0.35f
        const val CLOSE = 0.75f
        const val ENOUGH = 0.6f
    }
}
