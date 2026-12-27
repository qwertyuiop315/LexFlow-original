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
            listOfNotNull(due(matter).takeIf { !matter.pursuing }, noReply(matter)) +
                assessment.deadlines.takeIf { matter.pursuing }.orEmpty().flatMap { deadline(matter, it) }
        val quietUntil = matter.snoozedUntil?.atTime(HOUR)
        return planned.map { if (quietUntil != null && it.at < quietUntil) it.copy(at = quietUntil) else it }.sortedBy { it.at }
    }

    private fun due(matter: Matter): Reminder? {
        val promise = matter.promise ?: return null
        val due = promise.due ?: return null
        val what = listOfNotNull(promise.what, matter.outstanding?.toString()).joinToString(" ")
        return Reminder(matter.id, ReminderKind.DUE, due.atTime(HOUR), "${matter.counterpart}答应今天$what", "兑现了吗？")
    }

    private fun noReply(matter: Matter): Reminder? {
        val until = matter.lastAction?.waitUntil?.takeIf { matter.pursuing && matter.unansweredReply == null } ?: return null
        return Reminder(matter.id, ReminderKind.NO_REPLY, until.atTime(HOUR), "${matter.counterpart}一直没有回复", "「${matter.title}」等的日子到了，看看下一步怎么办")
    }

    private fun deadline(matter: Matter, deadline: Deadline): List<Reminder> =
        DEADLINE_DAYS.map { days ->
            val on: Day = deadline.endsOn.minusDays(days.toLong())
            Reminder(matter.id, ReminderKind.DEADLINE, on.atTime(HOUR), "${deadline.limit.title}还剩 $days 天", "「${matter.title}」${deadline.because}")
        }
}
