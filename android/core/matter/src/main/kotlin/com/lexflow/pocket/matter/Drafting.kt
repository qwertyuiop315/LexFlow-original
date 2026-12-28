package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.DraftForm
import com.lexflow.pocket.knowledge.DraftTemplate
import com.lexflow.pocket.knowledge.FactField
import com.lexflow.pocket.knowledge.FactKind
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.knowledge.Position
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.Verdict

/** 写稿人自己的信息，由用户在设置里填。没填就在文稿里留空。 */
data class Author(val name: String? = null, val contact: String? = null, val address: String? = null)

/** 按剧本里的模板写稿。只填已经确认过的事实和用户采纳的证据卡，不补充、不猜测。 */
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
        // 只列支撑这些要求的条文，和这份文书本身要引的那几条。怎么办手续的规定不写进文书；短消息里堆法条会显得生硬，也不列。
        val laws = if (template.form == DraftForm.DOCUMENT) (positions.flatMap { it.laws } + template.laws).distinct() else emptyList()
        // 消息里说今年的日子不用带年份，正式文书要写全。
        val date = { day: Day -> if (template.form == DraftForm.DOCUMENT || day.year != today.year) readable(day) else "${day.monthValue} 月 ${day.dayOfMonth} 日" }
        val facts = facts(matter, playbook, date)
        val values =
            facts.mapValues { (_, value) -> value?.let(::compact) } +
                mapOf(
                    "me" to author.name,
                    "contact" to author.contact,
                    "my_address" to author.address,
                    "today" to compact(date(today)),
                    "deadline_date" to compact(date(today.plusDays(replyWithin.toLong()))),
                    "positions" to numbered(positions.map { it.title }),
                    "evidence_list" to numbered(matter.evidence.map(::listed)),
                    "law_list" to numbered(laws.mapNotNull(pack::cite)),
                    "findings" to numbered(matter.findings.flatMap { finding -> matter.adoptedCards(finding).map { "${it.observation}（${it.limit}）" } }),
                    "quotes" to numbered(matter.evidence.flatMap { it.inspection?.signs.orEmpty() }.map { "「${it.quote}」" }.distinct()),
                )
        val rendered = Template.render(compact(template.tones[tone] ?: template.tones.values.first()), values)
        return Draft(
            id = template.id,
            template = template.id,
            title = template.title,
            tone = if (tone in template.tones) tone else template.tones.keys.first(),
            text = rendered.text,
            basis = facts(matter, playbook).filter { (name, value) -> name in rendered.used && value != null }.mapValues { (_, value) -> value.orEmpty() },
            laws = laws,
        )
    }

    /** 默认只写有材料支撑的要求；什么材料都还没有时，先写最基本的一条。 */
    fun suggestedPositions(matter: Matter): List<Position> {
        val board = EvidenceBoard.of(playbook, matter)
        val supported = board.elements.filter { it.coverage > 0 }.map { it.element.id }.toSet()
        return playbook.positions.filter { it.requires.isNotEmpty() && supported.containsAll(it.requires) }.ifEmpty { playbook.positions.take(1) }
    }

    /** 这份稿子要用、还没填的事实，写之前先问。 */
    fun missingFacts(template: DraftTemplate, matter: Matter): List<FactField> =
        playbook.facts.filter { fact -> fact.id !in matter.facts && template.uses(fact.id) }

    /** 稿子里要称呼对方，但还不知道是谁。 */
    fun missingCounterpart(template: DraftTemplate, matter: Matter): Boolean = matter.counterpart == null && template.uses("other")

    private fun DraftTemplate.uses(name: String): Boolean = tones.values.any { "{{$name}}" in it }

    /** 带上文件指纹，别人拿到原件就能核对是不是同一份。 */
    private fun listed(evidence: Evidence): String = evidence.title + evidence.sha256?.let { "（SHA-256：$it）" }.orEmpty()

    private fun numbered(lines: List<String>): String? =
        lines.takeIf { it.isNotEmpty() }?.withIndex()?.joinToString("\n") { (index, line) -> "${index + 1}. $line" }

    companion object {
        /** 汉字和数字之间的空格只是屏幕上好看，写给别人的稿子里不要。 */
        private val SPACING = Regex("""(?<=[\u4e00-\u9fa5，。、：；（]) +(?=\d|\{\{)|(?<=\d|\}\}) +(?=[\u4e00-\u9fa5，。、：；）])""")

        private fun compact(text: String): String = text.replace(SPACING, "")

        /** 文稿引用的事实。事实变了，用旧事实写的稿子就要更新。 */
        private fun facts(matter: Matter, playbook: Playbook, date: (Day) -> String = ::readable): Map<String, String?> =
            playbook.facts.associate { it.id to shown(it, matter, date) } +
                mapOf("other" to (matter.counterpart ?: playbook.counterparty), "subject" to matter.title, "finding" to finding(matter))

        private fun shown(fact: FactField, matter: Matter, date: (Day) -> String): String? =
            when (fact.kind) {
                FactKind.MONEY -> matter.money(fact.id)?.toString()
                FactKind.DATE -> matter.day(fact.id)?.let(date)
                FactKind.TEXT, FactKind.LINK -> matter.facts[fact.id]
            }

        /** 一句话的鉴别结果。没看出来、没法判断时不写，写了只会误导人。 */
        private fun finding(matter: Matter): String? {
            val finding = matter.finding ?: return null
            val seen = (matter.adoptedCards(finding).ifEmpty { finding.cards }).firstOrNull()?.observation.orEmpty().removeSuffix("。")
            return when (finding.verdict) {
                Verdict.DECLARED -> "写明是 AI 生成（$seen）"
                Verdict.CLUES -> "有 AI 生成的线索，还没有确认（$seen）"
                Verdict.CAPTURED -> "带有拍摄凭证（$seen）"
                Verdict.NOTHING, Verdict.UNCLEAR -> null
            }
        }

        fun outdatedFacts(draft: Draft, matter: Matter, playbook: Playbook): List<String> {
            val now = facts(matter, playbook)
            val labels = playbook.facts.associate { it.id to it.label } + mapOf("other" to "对方称呼", "finding" to "鉴别结果")
            return labels.mapNotNull { (name, label) ->
                val before = draft.basis[name]
                val after = now[name]
                if (before == null || before == after) null else "${label}从「$before」变成「${after ?: "没有结论"}」"
            }
        }
    }
}
