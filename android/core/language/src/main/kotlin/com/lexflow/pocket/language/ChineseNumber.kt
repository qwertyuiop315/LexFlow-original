package com.lexflow.pocket.language

import java.math.BigDecimal

/** 中文数字换算，兼顾口语省略：「两千八」是 2800，「一百零二」是 102。 */
object ChineseNumber {
    private val DIGITS =
        mapOf(
            '零' to 0, '〇' to 0, '一' to 1, '二' to 2, '两' to 2, '三' to 3, '四' to 4,
            '五' to 5, '六' to 6, '七' to 7, '八' to 8, '九' to 9,
        )
    private val UNITS = mapOf('十' to 10L, '百' to 100L, '千' to 1_000L)

    /** 能出现在中文数字里的字，供其他规则拼正则。 */
    const val CHARS = "零〇一二两三四五六七八九十百千万"

    fun parse(text: String): Long? {
        if (text.isEmpty() || text.any { it !in CHARS }) return null
        if (text.length > 1 && text.all { it in DIGITS }) {
            // 逐字念的数字，如「二八〇〇」。
            return text.fold(0L) { total, char -> total * 10 + DIGITS.getValue(char) }
        }
        val split = text.indexOf('万')
        if (split < 0) return section(text)
        val high = if (split == 0) return null else section(text.substring(0, split)) ?: return null
        val rest = text.substring(split + 1)
        if (rest.isEmpty()) return high * 10_000
        // 「三万五」省略了「千」。
        if (rest.length == 1 && rest[0] in DIGITS) return high * 10_000 + DIGITS.getValue(rest[0]) * 1_000L
        return section(rest)?.let { high * 10_000 + it }
    }

    /** 「两三」「三五」这类说法是个范围，返回较大的那个数；不是范围时返回空。 */
    fun upperOfRange(text: String): Long? {
        val (low, high) = text.takeIf { it.length == 2 }?.map { DIGITS[it] ?: return null } ?: return null
        return high.toLong().takeIf { low > 0 && (high == low + 1 || low == 3 && high == 5) }
    }

    /** 阿拉伯数字或中文数字，都能读就返回数值。 */
    fun parseAny(text: String): BigDecimal? =
        text.replace(",", "").toBigDecimalOrNull() ?: parse(text)?.let(BigDecimal::valueOf)

    private fun section(text: String): Long? {
        var total = 0L
        var digit: Long? = null
        var lastUnit = 0L
        var sawZero = false
        for (char in text) {
            val unit = UNITS[char]
            when {
                unit != null -> {
                    total += (digit ?: if (total == 0L) 1L else return null) * unit
                    lastUnit = unit
                    digit = null
                    sawZero = false
                }
                char == '零' || char == '〇' -> sawZero = true
                digit != null -> return null
                else -> digit = DIGITS.getValue(char).toLong()
            }
        }
        val tail = digit ?: return total
        // 末尾只剩一个数字时，它的单位是前一个单位的十分之一；中间说了「零」就按个位算。
        return total + if (lastUnit >= 100 && !sawZero) tail * (lastUnit / 10) else tail
    }
}
