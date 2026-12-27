package com.lexflow.pocket.language

import com.lexflow.pocket.model.Certainty
import com.lexflow.pocket.model.DueDate
import com.lexflow.pocket.model.TextSpan
import java.time.DateTimeException
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth
import java.time.temporal.ChronoUnit
import java.time.temporal.TemporalAdjusters

/**
 * 文字里的一处时间说法。[due] 为空表示说了时间但换算不出日期，如「尽快」「退租后 7 天内」。
 * 后一种说清了多久，只是不知道从哪天算起，[bounded] 为真。
 */
data class TimeMention(val span: TextSpan, val phrase: String, val due: DueDate?, val reason: String, val bounded: Boolean = due != null)

/**
 * 把口语里的时间说法换算成日期。
 *
 * 一律以这句话说出的那天为起点；一周从周一开始。含糊说法（「过两天」）给出
 * 推算日期但标为约数，依赖其他事件的说法（「退租后 7 天内」）不硬猜。
 */
object DueDateParser {
    private const val N = """(?:\d{1,3}|[${ChineseNumber.CHARS}]{1,4})"""
    private const val WEEK = "(?:周|星期|礼拜)"
    private const val BEFORE = "(?:之前|以前|前)?"

    private data class Outcome(val date: LocalDate?, val certainty: Certainty, val reason: String, val bounded: Boolean = date != null)

    private class Rule(pattern: String, val resolve: (MatchResult, LocalDate) -> Outcome?) {
        val regex = Regex(pattern)
    }

    private fun exact(date: LocalDate, reason: String) = Outcome(date, Certainty.EXACT, reason)

    private fun rough(date: LocalDate, reason: String) = Outcome(date, Certainty.APPROXIMATE, reason)

    private fun unknown(reason: String) = Outcome(null, Certainty.APPROXIMATE, reason)

    private val RULES =
        listOf(
            // 依赖其他事件：先于「N 天内」匹配，避免把起点错当成说话当天。
            Rule("""[\u4e00-\u9fa5]{1,6}(?:后|之后|以后)的?$N(?:-$N)?(?:天|个工作日|小时)(?:之内|以内|内)?""") { m, _ ->
                if (m.value.startsWith("今") || m.value.startsWith("明")) null else unknown("从「${m.value.substringBefore("后")}」那天起算，起点还不知道").copy(bounded = true)
            },
            Rule("""(20\d{2})\s*[年./-]\s*(\d{1,2})\s*[月./-]\s*(\d{1,2})\s*[日号]?$BEFORE""") { m, _ ->
                date(m.int(1), m.int(2), m.int(3))?.let { exact(it, "写明了日期") }
            },
            Rule("""下个?月($N)[号日]$BEFORE""") { m, base ->
                dayOf(YearMonth.from(base).plusMonths(1), m.number(1))?.let { exact(it, "下个月的 ${it.dayOfMonth} 日") }
            },
            Rule("""(?<![\d.])($N)月($N)[日号]?$BEFORE""") { m, base ->
                monthDay(m.number(1), m.number(2), base)?.let { exact(it, "写明了月和日") }
            },
            Rule("""(?<![\d.])(\d{1,2})[./](\d{1,2})[日号]?(?:之前|以前|前)""") { m, base ->
                monthDay(m.int(1), m.int(2), base)?.let { exact(it, "写明了月和日") }
            },
            Rule("""(?:这个|本|这)月($N)[号日]$BEFORE""") { m, base ->
                dayOf(YearMonth.from(base), m.number(1))?.let { exact(it, "本月的 ${it.dayOfMonth} 日") }
            },
            Rule("""(?<![\d月.])($N)[号日](?![楼线店桌院门机码床])$BEFORE""") { m, base ->
                val day = m.number(1)
                val month = YearMonth.from(base)
                val date = dayOf(month, day)?.takeIf { it >= base } ?: dayOf(month.plusMonths(1), day)
                date?.let { exact(it, if (it.month == base.month) "本月的 $day 日" else "本月 $day 日已过，按下个月算") }
            },
            Rule("""下个?月(?:初|上旬)""") { _, base -> rough(YearMonth.from(base).plusMonths(1).atDay(5), "「月初」按 5 日算") },
            Rule("""下个?月(?:中旬?|中)""") { _, base -> rough(YearMonth.from(base).plusMonths(1).atDay(15), "「月中」按 15 日算") },
            Rule("""下个?月(?:底|末)?$BEFORE""") { m, base ->
                val last = YearMonth.from(base).plusMonths(1).atEndOfMonth()
                if ('底' in m.value || '末' in m.value) exact(last, "下个月最后一天") else rough(last, "只说了下个月，按最后一天算")
            },
            Rule("""(?:这个|本|这)?月(?:底|末)$BEFORE|(?:这个|本|这)月(?:之内|以内|内)""") { _, base ->
                exact(YearMonth.from(base).atEndOfMonth(), "本月最后一天")
            },
            Rule("""月初""") { _, base -> rough(YearMonth.from(base).plusMonths(1).atDay(5), "「月初」按下月 5 日算") },
            Rule("""(?:这个|本)?月中旬?""") { _, base ->
                val middle = YearMonth.from(base).atDay(15)
                rough(if (middle >= base) middle else middle.plusMonths(1), "「月中」按 15 日算")
            },
            Rule("""(下下|下个?|这个?|本)?$WEEK([一二三四五六日天])$BEFORE""") { m, base -> weekday(m, base) },
            Rule("""(下个?|这个?|本)?(?:周末|礼拜末)$BEFORE""") { m, base ->
                val sunday = base.with(TemporalAdjusters.nextOrSame(DayOfWeek.SUNDAY))
                val next = m.groupValues[1].startsWith("下")
                exact(if (next) sunday.plusWeeks(1) else sunday, if (next) "下周日" else "本周日")
            },
            Rule("""下个?$WEEK(?:内|之内|以内|前|之前)?""") { _, base ->
                rough(base.with(TemporalAdjusters.nextOrSame(DayOfWeek.SUNDAY)).plusWeeks(1), "只说了下周，按下周日算")
            },
            Rule("""(?:这个?|本)$WEEK(?:内|之内|以内)""") { _, base ->
                exact(base.with(TemporalAdjusters.nextOrSame(DayOfWeek.SUNDAY)), "本周日")
            },
            Rule("""(?:$N\s*[-~到至]\s*)?($N)\s*个?工作日(?:之内|以内|内|后|之后|以后)?""") { m, base ->
                val days = m.number(1)
                exact(plusWorkingDays(base, days), "往后数 $days 个工作日，只跳过周末，没有算法定节假日")
            },
            Rule("""(?:$N\s*[-~到至]\s*)?($N)\s*(?:个?小时)(?:之内|以内|内|后|之后)""") { m, base ->
                val hours = m.number(1)
                exact(base.plusDays(((hours + HOURS_PER_DAY - 1) / HOURS_PER_DAY).toLong()), "$hours 小时后")
            },
            Rule("""(?:$N\s*[-~到至]\s*)?($N)\s*天(?:之内|以内|内|后|之后|以后)""") { m, base ->
                exact(base.plusDays(m.number(1).toLong()), "${m.number(1)} 天后")
            },
            Rule("""半个?月(?:之内|以内|内|后|之后|以后)""") { _, base -> exact(base.plusDays(HALF_MONTH), "15 天后") },
            Rule("""($N)\s*个月(?:之内|以内|内|后|之后|以后)""") { m, base ->
                exact(base.plusMonths(m.number(1).toLong()), "${m.number(1)} 个月后")
            },
            Rule("""($N)\s*个?$WEEK(?:之内|以内|内|后|之后|以后)""") { m, base ->
                exact(base.plusWeeks(m.number(1).toLong()), "${m.number(1)} 周后")
            },
            Rule("""大后天(?:之前|前)?""") { _, base -> exact(base.plusDays(3), "3 天后") },
            Rule("""后天(?:之前|前)?""") { _, base -> exact(base.plusDays(2), "2 天后") },
            Rule("""明天(?:之前|前)?|明儿个?|明早|明晚|明日""") { _, base -> exact(base.plusDays(1), "第二天") },
            Rule("""今天(?:之内|内)?|今儿个?|今晚|今日|马上|立刻|立马|这就|现在就|一会儿?|待会儿?|等会儿?|等下|晚点|晚些时候|下班前""") { _, base ->
                exact(base, "当天")
            },
            Rule("""这两天|这一两天|一两天内?""") { _, base -> rough(base.plusDays(2), "「这两天」按 2 天后算") },
            Rule("""[过再][两几]天|这几天""") { m, base -> rough(base.plusDays(3), "「${m.value}」按 3 天后算") },
            Rule("""(?:过?年前|春节前|过年之前)""") { _, base ->
                springFestivalAfter(base)?.let { exact(it.minusDays(1), "春节前一天") } ?: unknown("不知道哪一年的春节")
            },
            Rule("""年底$BEFORE|年末|元旦(?:之前|以前|前)""") { _, base -> exact(LocalDate.of(base.year, 12, 31), "今年最后一天") },
            Rule("""国庆(?:节)?(?:之前|以前|前)""") { _, base ->
                val day = LocalDate.of(base.year, 9, 30)
                exact(if (day >= base) day else day.plusYears(1), "国庆节前一天")
            },
            Rule("""尽快|回头|有空|有时间|到时候|改天|年后|过完年|过段时间|过一?阵子?|过些日子|发工资(?:那天|了|后|的时候)?|工资发了|资金到位|等通知""") { m, _ ->
                unknown("「${m.value}」没有说具体哪天")
            },
        )

    fun parse(text: String, saidOn: LocalDate): List<TimeMention> {
        val found = mutableListOf<TimeMention>()
        RULES.forEach { rule ->
            rule.regex.findAll(text).forEach { match ->
                val span = TextSpan(match.range.first, match.range.last + 1)
                val outcome = if (found.none { it.span.overlaps(span) }) rule.resolve(match, saidOn) else null
                if (outcome != null) {
                    val due = outcome.date?.let { DueDate(it, match.value, outcome.certainty, outcome.reason) }
                    found += TimeMention(span, match.value, due, outcome.reason, outcome.bounded)
                }
            }
        }
        return found.sortedBy { it.span.start }
    }

    private fun weekday(match: MatchResult, base: LocalDate): Outcome {
        val prefix = match.groupValues[1]
        val target = "一二三四五六日天".indexOf(match.groupValues[2]).let { DayOfWeek.of(if (it >= 6) 7 else it + 1) }
        val inThisWeek = base.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)).with(TemporalAdjusters.nextOrSame(target))
        val name = "周${match.groupValues[2]}"
        return when {
            prefix == "下下" -> exact(inThisWeek.plusWeeks(2), "下下$name")
            prefix.startsWith("下") -> exact(inThisWeek.plusWeeks(1), "下$name")
            inThisWeek < base -> exact(inThisWeek.plusWeeks(1), "下$name，因为本$name 已经过了")
            else -> exact(inThisWeek, "本$name")
        }
    }

    private fun plusWorkingDays(start: LocalDate, count: Int): LocalDate {
        var date = start
        var left = count
        while (left > 0) {
            date = date.plusDays(1)
            if (date.dayOfWeek != DayOfWeek.SATURDAY && date.dayOfWeek != DayOfWeek.SUNDAY) left--
        }
        return date
    }

    /** 只有月和日时，取离说话那天最近的一次：12 月说「1 月 5 日」指明年，说「11 月 30 日」指刚过去的。 */
    private fun monthDay(month: Int, day: Int, base: LocalDate): LocalDate? =
        (-1..1)
            .mapNotNull { date(base.year + it, month, day) }
            .minByOrNull { kotlin.math.abs(ChronoUnit.DAYS.between(base, it)) }

    private fun dayOf(month: YearMonth, day: Int): LocalDate? = if (month.isValidDay(day)) month.atDay(day) else null

    private fun date(year: Int, month: Int, day: Int): LocalDate? =
        try {
            LocalDate.of(year, month, day)
        } catch (_: DateTimeException) {
            null
        }

    private fun MatchResult.int(group: Int): Int = groupValues[group].toInt()

    /** 「两三天内」按较晚的那天算，宁可晚提醒，不提前催错。 */
    private fun MatchResult.number(group: Int): Int =
        (ChineseNumber.upperOfRange(groupValues[group]) ?: ChineseNumber.parseAny(groupValues[group])?.toLong() ?: 0L).toInt()

    private fun springFestivalAfter(base: LocalDate): LocalDate? = SPRING_FESTIVALS.firstOrNull { it > base }

    private const val HOURS_PER_DAY = 24
    private const val HALF_MONTH = 15L

    /** 春节没有简单算式，按已公布的历法列到 2035 年。 */
    private val SPRING_FESTIVALS =
        listOf(
            "2026-02-17", "2027-02-06", "2028-01-26", "2029-02-13", "2030-02-03",
            "2031-01-23", "2032-02-11", "2033-01-31", "2034-02-19", "2035-02-08",
        ).map(LocalDate::parse)
}
