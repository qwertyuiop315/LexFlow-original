package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.knowledge.Restart
import com.lexflow.pocket.knowledge.TimeLimit
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.Stance
import java.time.temporal.ChronoUnit

/** 一个法律期限。[because] 说明从哪天、为什么开始算；[met] 表示期限内已经办了该办的事，不用再盯着。 */
data class Deadline(val limit: TimeLimit, val startsOn: Day, val endsOn: Day, val daysLeft: Int, val because: String, val met: Boolean = false)

/** 推算法律期限。起算日不知道时不猜，交给界面去问。 */
object Deadlines {
    fun of(playbook: Playbook, matter: Matter, today: Day): List<Deadline> =
        playbook.timeLimits.mapNotNull { limit ->
            val base = matter.day(limit.from) ?: return@mapNotNull null
            val (startsOn, restart) = limit.started(base, matter)
            val endsOn = limit.endFrom(startsOn)
            val because =
                if (restart == null) "从${playbook.fact(limit.from)?.label.orEmpty()}（${readable(base)}）起算" else "${restart.label}，从 ${readable(startsOn)}重新起算"
            val met = matter.actions.any { it.on in startsOn..endsOn && playbook.option(it.option)?.meets(limit) == true && !it.restarts(limit) }
            Deadline(limit, startsOn, endsOn, ChronoUnit.DAYS.between(today, endsOn).toInt(), because, met)
        }.sortedBy { it.endsOn }

    /** 还没问到起算日、暂时算不出来的期限。 */
    fun unknown(playbook: Playbook, matter: Matter): List<TimeLimit> = playbook.timeLimits.filter { matter.day(it.from) == null }

    /** 催过对方，期限是重新算，不是已经赶上。 */
    private fun MatterEvent.ActionTaken.restarts(limit: TimeLimit) = direct && Restart.DEMAND in limit.restartsOn

    private fun TimeLimit.endFrom(start: Day): Day = start.plusYears(years.toLong()).plusMonths(months.toLong()).plusDays(days.toLong())

    /**
     * 从 [base] 开始，按先后一次次看有没有重新起算，返回最后从哪天算、因为什么。
     *
     * 已经过期的，再催也不会重新算。对方在过期后答应处理的仍然算数，不能再拿过期当理由（民法典第一百九十二条）。
     */
    private fun TimeLimit.started(base: Day, matter: Matter): Pair<Day, Restart?> =
        restartsOn.flatMap { restart -> days(restart, matter).map { it to restart } }.sortedBy { it.first }.fold(base to null) { current: Pair<Day, Restart?>, next ->
            val counts = next.first > current.first && (next.second == Restart.AGREE || next.first <= endFrom(current.first))
            if (counts) next else current
        }

    private fun days(restart: Restart, matter: Matter): List<Day> =
        when (restart) {
            Restart.DEMAND -> matter.actions.filter { it.direct }.map { it.on }
            Restart.AGREE -> matter.replies.filter { it.act == Stance.AGREE || it.act == Stance.PARTIAL }.map { it.receivedOn }
        }
}

fun readable(day: Day): String = "${day.year} 年 ${day.monthValue} 月 ${day.dayOfMonth} 日"
