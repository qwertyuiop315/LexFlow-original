package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.knowledge.Restart
import com.lexflow.pocket.knowledge.StartPoint
import com.lexflow.pocket.knowledge.TimeLimit
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.SpeechAct
import java.time.temporal.ChronoUnit

/** 一个法律期限。[because] 说明从哪天、为什么开始算；[met] 表示期限内已经办了该办的事，不用再盯着。 */
data class Deadline(val limit: TimeLimit, val startsOn: Day, val endsOn: Day, val daysLeft: Int, val because: String, val met: Boolean = false)

/** 推算法律期限。起算日不知道时不猜，交给界面去问。 */
object Deadlines {
    /** 聊天里通常看不出、只能问用户的起算日。 */
    val ASKED = setOf(StartPoint.PURCHASE_DATE, StartPoint.RECEIVED_DATE, StartPoint.END_DATE)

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
                    "${restarted.second.label}，从 ${readable(startsOn)}重新起算"
                }
            val met = matter.actions.any { it.on in startsOn..endsOn && playbook.option(it.option)?.meets(limit) == true && !it.restarts(limit) }
            Deadline(limit, startsOn, endsOn, ChronoUnit.DAYS.between(today, endsOn).toInt(), because, met)
        }.sortedBy { it.endsOn }

    /** 还没问到起算日、暂时算不出来的期限。 */
    fun unknown(playbook: Playbook, matter: Matter): List<TimeLimit> = playbook.timeLimits.filter { it.from in ASKED && it.from !in matter.dates }

    /** 催过对方，期限是重新算，不是已经赶上。 */
    private fun MatterEvent.ActionTaken.restarts(limit: TimeLimit) = direct && Restart.DEMAND in limit.restartsOn

    private fun start(point: StartPoint, matter: Matter): Day? =
        matter.dates[point]
            ?: when (point) {
                StartPoint.DUE_DATE -> matter.promises.firstNotNullOfOrNull { it.due }
                StartPoint.AWARE_DATE -> matter.promises.firstNotNullOfOrNull { it.due }?.plusDays(1)
                StartPoint.PURCHASE_DATE, StartPoint.RECEIVED_DATE, StartPoint.END_DATE -> null
            }

    private fun lastDay(restart: Restart, matter: Matter): Day? =
        when (restart) {
            Restart.DEMAND -> matter.actions.filter { it.direct }.maxOfOrNull { it.on }
            Restart.AGREE -> matter.replies.filter { it.act in ACKNOWLEDGED }.maxOfOrNull { it.receivedOn }
            Restart.PAY_PART -> matter.payments.maxOfOrNull { it.on }
        }

    private val ACKNOWLEDGED = setOf(SpeechAct.PROMISE, SpeechAct.ADMIT, SpeechAct.PARTIAL)
}

fun readable(day: Day): String = "${day.year} 年 ${day.monthValue} 月 ${day.dayOfMonth} 日"
