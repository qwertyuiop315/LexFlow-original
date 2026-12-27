package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.knowledge.Restart
import com.lexflow.zuoshu.knowledge.StartPoint
import com.lexflow.zuoshu.knowledge.TimeLimit
import com.lexflow.zuoshu.model.Day
import com.lexflow.zuoshu.model.SpeechAct
import java.time.temporal.ChronoUnit

/** 一个法律期限。[because] 说明从哪天、为什么开始算。 */
data class Deadline(val limit: TimeLimit, val startsOn: Day, val endsOn: Day, val daysLeft: Int, val because: String)

/** 推算法律期限。起算日不知道时不猜，交给界面去问。 */
object Deadlines {
    fun of(playbook: Playbook, matter: Matter, today: Day): List<Deadline> =
        playbook.timeLimits.mapNotNull { limit ->
            val base = start(limit.from, matter) ?: return@mapNotNull null
            val restart = limit.restartsOn.mapNotNull { restart -> lastDay(restart, matter)?.let { it to restart } }.maxByOrNull { it.first }
            val restarted = restart?.takeIf { it.first > base }
            val startsOn = restarted?.first ?: base
            val endsOn = startsOn.plusYears(limit.years.toLong()).plusMonths(limit.months.toLong()).plusDays(limit.days.toLong())
            val because =
                if (restarted == null) {
                    "从${limit.from.label}（${readable(base)}）起算"
                } else {
                    "${restarted.second.label}，从 ${readable(startsOn)} 重新起算"
                }
            Deadline(limit, startsOn, endsOn, ChronoUnit.DAYS.between(today, endsOn).toInt(), because)
        }.sortedBy { it.endsOn }

    /** 还缺哪些日期才能算出期限。 */
    fun missingDates(playbook: Playbook, matter: Matter): Set<StartPoint> =
        playbook.timeLimits.map { it.from }.filter { start(it, matter) == null }.toSet()

    private fun start(point: StartPoint, matter: Matter): Day? =
        matter.dates[point]
            ?: when (point) {
                StartPoint.DUE_DATE -> matter.promises.firstNotNullOfOrNull { it.due }
                StartPoint.AWARE_DATE -> matter.promises.firstNotNullOfOrNull { it.due }?.plusDays(1)
                StartPoint.PURCHASE_DATE, StartPoint.END_DATE -> null
            }

    private fun lastDay(restart: Restart, matter: Matter): Day? =
        when (restart) {
            Restart.DEMAND -> matter.actions.maxOfOrNull { it.on }
            Restart.AGREE -> matter.replies.filter { it.act in ACKNOWLEDGED }.maxOfOrNull { it.receivedOn }
            Restart.PAY_PART -> matter.payments.maxOfOrNull { it.on }
        }

    private val ACKNOWLEDGED = setOf(SpeechAct.PROMISE, SpeechAct.ADMIT, SpeechAct.PARTIAL)
}

fun readable(day: Day): String = "${day.year} 年 ${day.monthValue} 月 ${day.dayOfMonth} 日"
