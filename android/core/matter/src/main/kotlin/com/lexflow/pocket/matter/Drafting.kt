package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.DraftForm
import com.lexflow.pocket.knowledge.DraftTemplate
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.knowledge.Position
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.model.Day

/** 写稿人自己的信息，由用户在设置里填。[address] 是自己的住址，和事情发生的地方不是一回事。没填就在文稿里留空。 */
data class Author(val name: String? = null, val contact: String? = null, val address: String? = null)

/** 按剧本里的模板写稿。只填已经确认过的事实，不补充、不猜测。 */
class Drafting(private val pack: KnowledgePack, private val playbook: Playbook) {
    fun compose(
        template: DraftTemplate,
        matter: Matter,
        tone: Tone,
        today: Day,
        author: Author = Author(),
        positions: List<Position> = suggestedPositions(matter),
        replyWithin: Int = 7,
    ): Draft {
        // 只列支撑这些要求的条文，怎么办手续的规定不写进文书；短消息里堆法条会显得生硬，也不列。
        val laws = if (template.form == DraftForm.DOCUMENT) positions.flatMap { it.laws }.distinct() else emptyList()
        // 聊天里说今年的日子不用带年份，正式文书要写全。
        val date = { day: Day -> if (template.form == DraftForm.DOCUMENT || day.year != today.year) readable(day) else "${day.monthValue} 月 ${day.dayOfMonth} 日" }
        val values =
            facts(matter, date).mapValues { (name, value) -> if (name == "promise_quote") value else value?.let(::compact) } +
                mapOf(
                    "me" to author.name,
                    "contact" to author.contact,
                    "my_address" to author.address,
                    "today" to compact(date(today)),
                    "deadline_date" to compact(date(today.plusDays(replyWithin.toLong()))),
                    "positions" to numbered(positions.map { it.title }),
                    "evidence_list" to numbered(matter.evidence.map { it.title }),
                    "law_list" to numbered(laws.mapNotNull(pack::cite)),
                )
        val source = template.tones[tone] ?: template.tones.values.first()
        val rendered = Template.render(compact(source), values)
        return Draft(
            id = template.id,
            template = template.id,
            title = template.title,
            tone = if (tone in template.tones) tone else template.tones.keys.first(),
            text = rendered.text,
            basis = facts(matter).filter { (name, value) -> name in rendered.used && value != null }.mapValues { (_, value) -> value.orEmpty() },
            laws = laws,
        )
    }

    /** 默认只写有材料支撑的要求；什么材料都还没有时，先写最基本的一条。 */
    fun suggestedPositions(matter: Matter): List<Position> {
        val board = EvidenceBoard.of(playbook, matter)
        val supported = board.elements.filter { it.coverage > 0 }.map { it.element.id }.toSet()
        return playbook.positions.filter { it.requires.isNotEmpty() && supported.containsAll(it.requires) }.ifEmpty { playbook.positions.take(1) }
    }

    private fun numbered(lines: List<String>): String? =
        lines.takeIf { it.isNotEmpty() }?.withIndex()?.joinToString("\n") { (index, line) -> "${index + 1}. $line" }

    companion object {
        private val LABELS = mapOf("amount" to "金额", "due_date" to "约定日期", "promise_quote" to "对方原话", "other" to "对方称呼", "address" to "地点")

        /** 这份文稿要写地点。 */
        fun needsPlace(template: DraftTemplate): Boolean = template.tones.values.any { "{{address}}" in it }

        /** 汉字和数字之间的空格只是屏幕上好看，写给别人的稿子里不要。 */
        private val SPACING = Regex("""(?<=[\u4e00-\u9fa5，。、：；（]) +(?=\d|\{\{)|(?<=\d|\}\}) +(?=[\u4e00-\u9fa5，。、：；）])""")

        private fun compact(text: String): String = text.replace(SPACING, "")

        /** 文稿引用的事实。事实变了，用旧事实写的稿子就要更新。 */
        private fun facts(matter: Matter, date: (Day) -> String = ::readable): Map<String, String?> =
            mapOf(
                "other" to matter.counterpart,
                "subject" to matter.title,
                "amount" to matter.outstanding?.toString(),
                "due_date" to matter.due?.let(date),
                "promise_quote" to matter.promise?.quote,
                "promise_date" to matter.promise?.saidAt?.toLocalDate()?.let(date),
                "address" to matter.place,
            )

        fun outdatedFacts(draft: Draft, matter: Matter): List<String> {
            val now = facts(matter)
            return LABELS.mapNotNull { (name, label) ->
                val before = draft.basis[name]
                val after = now[name]
                if (before == null || after == null || before == after) null else "${label}从「$before」变成「$after」"
            }
        }
    }
}
