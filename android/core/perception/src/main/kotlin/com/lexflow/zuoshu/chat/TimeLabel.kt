package com.lexflow.zuoshu.chat

import java.time.DateTimeException
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.temporal.TemporalAdjusters

/**
 * 读懂聊天窗口中间的时间条，如「昨天 14:23」「星期三 20:11」「12月1日 下午2:30」。
 *
 * 这些写法大多是相对截图那一刻说的，所以要知道截图时间才能换算。
 */
object TimeLabel {
    private const val PERIOD = "(凌晨|清晨|早上|上午|中午|下午|傍晚|晚上|[aApP][mM])?"
    private val CLOCK = Regex("""$PERIOD\s*(\d{1,2})[:：.](\d{2})(?:[:：]\d{2})?\s*([aApP][mM])?$""")
    private val FULL_DATE = Regex("""^(20\d{2})\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})\s*日?$""")
    private val MONTH_DAY = Regex("""^(\d{1,2})\s*[月/.\-]\s*(\d{1,2})\s*日?$""")
    private val WEEKDAY = Regex("""^(?:星期|周|礼拜)([一二三四五六日天])$""")
    private val AGO = Regex("""^(\d{1,2})\s*分钟前$""")

    fun parse(label: String, capturedAt: LocalDateTime): LocalDateTime? {
        val text = label.trim()
        if (text == "刚刚") return capturedAt
        AGO.find(text)?.let { return capturedAt.minusMinutes(it.groupValues[1].toLong()) }
        val clock = CLOCK.find(text) ?: return null
        val time = clockTime(clock) ?: return null
        val prefix = text.substring(0, clock.range.first).trim().trimEnd(',', '，')
        return day(prefix, capturedAt)?.atTime(time)
    }

    private fun clockTime(match: MatchResult): LocalTime? {
        val period = match.groupValues[1].ifEmpty { match.groupValues[4] }.lowercase()
        val hour = match.groupValues[2].toInt()
        val afternoon = period in setOf("下午", "傍晚", "晚上", "pm") || period == "中午" && hour < 11
        val adjusted =
            when {
                afternoon && hour < 12 -> hour + 12
                period in setOf("凌晨", "am") && hour == 12 -> 0
                else -> hour
            }
        return attempt { LocalTime.of(adjusted, match.groupValues[3].toInt()) }
    }

    private fun day(prefix: String, capturedAt: LocalDateTime): LocalDate? {
        val today = capturedAt.toLocalDate()
        if (prefix.isEmpty() || prefix == "今天") return today
        if (prefix == "昨天") return today.minusDays(1)
        if (prefix == "前天") return today.minusDays(2)
        WEEKDAY.find(prefix)?.let {
            val index = "一二三四五六日天".indexOf(it.groupValues[1]).coerceAtMost(6)
            return today.with(TemporalAdjusters.previous(DayOfWeek.of(index + 1)))
        }
        FULL_DATE.find(prefix)?.let { return date(it.int(1), it.int(2), it.int(3)) }
        MONTH_DAY.find(prefix)?.let {
            // 没写年份时，取截图之前最近的那一次。
            val sameYear = date(today.year, it.int(1), it.int(2)) ?: return null
            return if (sameYear > today) sameYear.minusYears(1) else sameYear
        }
        return null
    }

    private fun MatchResult.int(group: Int) = groupValues[group].toInt()

    private fun date(year: Int, month: Int, day: Int) = attempt { LocalDate.of(year, month, day) }

    private fun <T> attempt(block: () -> T): T? =
        try {
            block()
        } catch (_: DateTimeException) {
            null
        }
}
