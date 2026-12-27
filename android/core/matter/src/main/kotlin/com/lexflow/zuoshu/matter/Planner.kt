package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.ActionOption
import com.lexflow.zuoshu.knowledge.Circumstances
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.model.Day
import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.SpeechAct
import java.time.temporal.ChronoUnit

/** 从记录里算出来的现状，办法的打分规则就按它判断。 */
class Situation(playbook: Playbook, private val matter: Matter, private val today: Day) : Circumstances {
    val board: EvidenceBoard = EvidenceBoard.of(playbook, matter)
    val deadlines: List<Deadline> = Deadlines.of(playbook, matter, today)

    override val overdueDays: Int? = matter.due?.let { ChronoUnit.DAYS.between(it, today).toInt() }
    override val lastReply: SpeechAct? = matter.lastReply?.act
    override val replyCounts: Map<SpeechAct, Int> = matter.replies.groupingBy { it.act }.eachCount()
    override val silentDays: Int?
        get() {
            val asked = matter.actions.lastOrNull { it.direct }?.on ?: return null
            return if (matter.unansweredReply != null) null else ChronoUnit.DAYS.between(asked, today).toInt()
        }
    override val evidenceReady: Double get() = board.ready
    override val missingElements: Set<String> get() = board.missing
    override val answers: Map<String, String> get() = matter.answers
    override val amount: Money? get() = matter.outstanding ?: matter.amount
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
    fun rank(playbook: Playbook, now: Circumstances): List<RankedOption> =
        playbook.options
            .map { option ->
                val reasons = option.fit.filter { it.`when`.holds(now) }.map { Reason(it.score, it.because) }
                RankedOption(option, reasons.sumOf { it.score }, reasons)
            }
            // 分数相同时先用轻的办法。
            .sortedWith(compareByDescending<RankedOption> { it.score }.thenBy { it.option.stage }.thenBy { it.option.waitDays })
}
