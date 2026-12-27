package com.lexflow.zuoshu.chat

import java.time.DateTimeException
import java.time.LocalDateTime

/**
 * 从文件名看截图是什么时候截的。
 *
 * 聊天里写的是「昨天 14:32」，不知道哪天截的就换算不出日期；
 * 各家手机给截图起名时都带着时间，如 Screenshot_2026-12-01-14-35-22-08.jpg。
 */
object CaptureTime {
    private val STAMP = Regex("""(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})[-_. ]?(\d{2})[-_.]?(\d{2})[-_.]?(\d{2})""")

    fun fromName(name: String): LocalDateTime? =
        STAMP.find(name)?.destructured?.let { (year, month, day, hour, minute, second) ->
            try {
                LocalDateTime.of(year.toInt(), month.toInt(), day.toInt(), hour.toInt(), minute.toInt(), second.toInt())
            } catch (_: DateTimeException) {
                null
            }
        }
}
