package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.ActionOption
import com.lexflow.pocket.knowledge.Circumstances
import com.lexflow.pocket.knowledge.FactKind
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import java.time.temporal.ChronoUnit

/** 从记录里算出来的现状，办法的打分规则就按它判断。 */
class Situation(playbook: Playbook, private val matter: Matter, private val today: Day) : Circumstances {
    val board: EvidenceBoard = EvidenceBoard.of(playbook, matter)
    val deadlines: List<Deadline> = Deadlines.of(playbook, matter, today)

    override val verdict: Verdict? = matter.finding?.verdict
    override val media: Set<Media> = matter.evidence.mapNotNull { it.inspection?.media }.toSet()
    override val ploys: Set<Ploy> = matter.evidence.flatMap { it.inspection?.ploys.orEmpty() }.toSet()
    override val lastReply: Stance? = matter.lastReply?.act
    override val unanswered: Stance? = matter.unansweredReply?.act
    override val replyCounts: Map<Stance, Int> = matter.replies.groupingBy { it.act }.eachCount()
    override val silentDays: Int? get() = matter.askedOn?.let { ChronoUnit.DAYS.between(it, today).toInt() }
    override val evidenceReady: Double get() = board.ready
    override val missingElements: Set<String> get() = board.missing
    override val answers: Map<String, String> get() = matter.answers
    override val knownFacts: Set<String> get() = matter.facts.keys

    /** 金额取剧本里排在最前面的那个，后面的多半是它的组成部分。 */
    override val amount: Money? = playbook.facts.filter { it.kind == FactKind.MONEY }.firstNotNullOfOrNull { matter.money(it.id) }
    override val tried: Set<String> = matter.actions.map { it.option }.toSet()

    override fun daysToLimit(limit: String): Int? = deadlines.find { it.limit.id == limit && !it.met }?.daysLeft
}

data class Reason(val score: Int, val text: String)

data class RankedOption(val option: ActionOption, val score: Int, val reasons: List<Reason>) {
    val support: List<Reason> get() = reasons.filter { it.score > 0 }.sortedByDescending { it.score }
    val against: List<Reason> get() = reasons.filter { it.score < 0 }.sortedBy { it.score }
}

/** 给办法打分排序。分数全部来自剧本里写明的规则，每一分都有一句理由。 */
object Planner {
    fun rank(playbook: Playbook, now: Circumstances): List<RankedOption> {
        val guide = playbook.replies.find { it.act == now.unanswered }
        return playbook.options
            .map { option ->
                val rules = option.fit.filter { it.`when`.holds(now) }.map { Reason(it.score, it.because) }
                val reasons = if (guide?.suggest == option.id && option.id !in now.tried) rules + Reason(FOLLOW, guide.meaning) else rules
                RankedOption(option, reasons.sumOf { it.score }, reasons)
            }
            // 分数相同时先用轻的办法。
            .sortedWith(compareByDescending<RankedOption> { it.score }.thenBy { it.option.stage }.thenBy { it.option.waitDays })
    }

    /** 对方刚回话，先走剧本为这种回话写的那一步，办过的除外。 */
    private const val FOLLOW = 20
}
