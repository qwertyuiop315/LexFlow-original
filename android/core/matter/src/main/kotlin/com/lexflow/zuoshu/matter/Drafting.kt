package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.DraftForm
import com.lexflow.zuoshu.knowledge.DraftTemplate
import com.lexflow.zuoshu.knowledge.KnowledgePack
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.knowledge.Position
import com.lexflow.zuoshu.knowledge.Tone
import com.lexflow.zuoshu.model.Day

/** 写稿时要用、但聊天里通常没有的内容。全部由用户填，没填就在文稿里留空。 */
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
        val option = playbook.options.find { it.draft == template.id }
        // 短消息里堆法条会显得生硬，只有正式文书才列依据。
        val laws = if (template.form == DraftForm.DOCUMENT) (option?.laws.orEmpty() + positions.flatMap { it.laws }).distinct() else emptyList()
        val values =
            facts(matter) +
                mapOf(
                    "me" to author.name,
                    "contact" to author.contact,
                    "address" to author.address,
                    "today" to readable(today),
                    "deadline_date" to readable(today.plusDays(replyWithin.toLong())),
                    "positions" to numbered(positions.map { it.title }),
                    "evidence_list" to numbered(matter.evidence.map { it.title }),
                    "law_list" to numbered(laws.mapNotNull(pack::cite)),
                )
        val source = template.tones[tone] ?: template.tones.values.first()
        val rendered = Template.render(source, values)
        return Draft(
            id = template.id,
            template = template.id,
            title = template.title,
            tone = if (tone in template.tones) tone else template.tones.keys.first(),
            text = rendered.text,
            basis = rendered.used,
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
        private val LABELS = mapOf("amount" to "金额", "due_date" to "约定日期", "promise_quote" to "对方原话", "other" to "对方称呼")

        /** 文稿引用的事实。事实变了，用旧事实写的稿子就要更新。 */
        private fun facts(matter: Matter): Map<String, String?> =
            mapOf(
                "other" to matter.counterpart,
                "subject" to matter.title,
                "amount" to matter.outstanding?.toString(),
                "due_date" to matter.due?.let(::readable),
                "promise_quote" to matter.promise?.quote,
                "promise_date" to matter.promise?.saidAt?.toLocalDate()?.let(::readable),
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
