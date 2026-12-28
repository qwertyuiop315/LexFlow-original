package com.lexflow.pocket.matter

import com.lexflow.pocket.language.AmountParser
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.TextSimilarity
import com.lexflow.pocket.model.Money

/** 新内容可能属于哪件已有的事，以及为什么这么看。 */
data class MatterGuess(val matter: Matter, val score: Float, val reasons: List<String>)

/** 新送来的截图多半是老事情的后续。先认出是哪件，用户就不用再从列表里找。 */
class MatterMatcher(private val likeness: Likeness) {
    /** [title] 是聊天窗口的名字，多半就是对方。 */
    fun guess(sha256: String?, title: String?, text: String, matters: List<Matter>): MatterGuess? =
        matters.filter { it.phase != Phase.CLOSED }.map { compare(sha256, title, text, it) }.filter { it.score >= ENOUGH }.maxByOrNull { it.score }

    private fun compare(sha256: String?, title: String?, text: String, matter: Matter): MatterGuess {
        val signals = mutableListOf<Pair<Float, String>>()
        if (sha256 != null && matter.evidence.any { it.sha256 == sha256 }) signals += SAME_FILE to "就是同一个文件，之前看过"
        val other = matter.counterpart
        if (title != null && other != null && samePerson(title, other)) signals += SAME_PERSON to "都和「$other」有关"
        val amounts = AmountParser.parse(text).map { it.money }
        matter.amounts().firstOrNull { it in amounts }?.let { signals += SAME_AMOUNT to "都提到了 $it" }
        val lines = text.lines().filter { it.length >= SHORTEST_LINE }
        if (matter.evidence.mapNotNull { it.text }.any { old -> lines.any { line -> old.lines().any { it.length >= SHORTEST_LINE && likeness.between(line, it) >= CLOSE } } }) {
            signals += SAME_SUBJECT to "说的内容很接近"
        }
        return MatterGuess(matter, signals.sumOf { it.first.toDouble() }.toFloat(), signals.map { it.second })
    }

    private fun Matter.amounts(): List<Money> = evidence.mapNotNull { it.text }.flatMap(AmountParser::parse).map { it.money }

    private fun samePerson(title: String, counterpart: String): Boolean {
        val a = TextSimilarity.normalized(title)
        val b = TextSimilarity.normalized(counterpart)
        return a.length >= 2 && b.length >= 2 && (a in b || b in a)
    }

    private companion object {
        const val SAME_FILE = 1f
        const val SAME_PERSON = 0.6f
        const val SAME_AMOUNT = 0.3f
        const val SAME_SUBJECT = 0.35f
        const val CLOSE = 0.8f
        const val ENOUGH = 0.6f
        const val SHORTEST_LINE = 6
    }
}
