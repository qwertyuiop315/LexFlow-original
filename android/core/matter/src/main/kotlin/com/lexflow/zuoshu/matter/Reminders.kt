package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.model.Day
import java.time.LocalDateTime
import java.time.LocalTime

enum class ReminderKind {
    /** 约定的日子到了，问兑现没有。 */
    DUE,

    /** 发出去之后等的日子到了，对方还没回。 */
    NO_REPLY,

    /** 法律期限快到了。 */
    DEADLINE,
}

/** 一条要弹出的提醒。[key] 相同的只弹一次。 */
data class Reminder(val matter: String, val kind: ReminderKind, val at: LocalDateTime, val title: String, val body: String) {
    val key: String get() = "$matter/$kind/${at.toLocalDate()}"
}

/** 什么时候该提醒。只在用户需要做决定的日子提醒，平时不打扰。 */
object ReminderPlan {
    /** 上午 10 点：对方多半醒着，用户也来得及当天处理。 */
    private val HOUR = LocalTime.of(10, 0)
    private val DEADLINE_DAYS = listOf(30, 7, 1)

    fun of(assessment: Assessment): List<Reminder> {
        val matter = assessment.matter
        if (matter.outcome != null) return emptyList()
        val planned =
            listOfNotNull(due(assessment).takeIf { !matter.pursuing }, noReply(assessment)) +
                assessment.deadlines.filter { matter.pursuing && !it.met }.flatMap { deadline(matter, it) }
        val quietUntil = matter.snoozedUntil?.atTime(HOUR)
        return planned.map { if (quietUntil != null && it.at < quietUntil) it.copy(at = quietUntil) else it }.sortedBy { it.at }
    }

    private fun due(assessment: Assessment): Reminder? {
        val matter = assessment.matter
        val promise = matter.promise ?: return null
        val due = promise.due ?: return null
        val what = listOfNotNull(promise.what, matter.outstanding?.toString()).joinToString(" ")
        // 关机错过、过后补弹的，不能还说「今天」。
        val day = if (assessment.today > due) " ${due.monthValue} 月 ${due.dayOfMonth} 日" else "今天"
        return Reminder(matter.id, ReminderKind.DUE, due.atTime(HOUR), "${matter.counterpart}答应$day$what", "兑现了吗？")
    }

    private fun noReply(assessment: Assessment): Reminder? {
        val matter = assessment.matter
        val action = matter.pending?.takeIf { matter.pursuing && matter.unansweredReply == null } ?: return null
        val until = action.waitUntil ?: return null
        val title = if (action.direct) "${matter.counterpart}一直没有回复" else "「${assessment.playbook.option(action.option)?.title}」有结果了吗？"
        return Reminder(matter.id, ReminderKind.NO_REPLY, until.atTime(HOUR), title, "「${matter.title}」等的日子到了，看看下一步怎么办")
    }

    private fun deadline(matter: Matter, deadline: Deadline): List<Reminder> =
        // 期限本身就短的（如七天退货），起算以前的那几次不提醒。
        DEADLINE_DAYS.map { days -> days to deadline.endsOn.minusDays(days.toLong()) }.filter { (_, on) -> on > deadline.startsOn }.map { (days, on) ->
            Reminder(matter.id, ReminderKind.DEADLINE, on.atTime(HOUR), "${deadline.limit.title}还剩 $days 天", "「${matter.title}」${deadline.because}")
        }
}
