package com.lexflow.pocket.language

import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.TextSpan
import java.math.BigDecimal
import java.math.RoundingMode

/** 文字里出现的一处金额。 */
data class AmountMention(
    val span: TextSpan,
    val money: Money,
    val phrase: String,
    /** 「三百多」「大概两千」这类说法只是约数，要让用户确认。 */
    val approximate: Boolean = false,
)

/**
 * 找出文字中的金额。
 *
 * 聊天里的数字大多没有单位（「退你2800」），同时又夹着门牌号、年份、天数和手机号。
 * 所以分两步：带货币单位的直接认；没有单位的，必须前面有钱款相关的字，
 * 后面又不是别的计量单位，才当成金额。
 */
object AmountParser {
    private const val NUMBER = """\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?"""
    private const val CHINESE = "[${ChineseNumber.CHARS}]+"
    private const val CURRENCY = "元|块钱|块|圆|rmb|RMB"

    private val SYMBOL_FIRST = Regex("""(?:¥|￥|RMB|rmb)\s*($NUMBER)\s*([万wWkK千])?""")
    private val WITH_CURRENCY =
        Regex("""($NUMBER|$CHINESE)\s*([wWkK万千百])?(\d(?!\d)|[一二三四五六七八九](?=$CURRENCY))?\s*(多|来)?\s*(?:$CURRENCY)""")
    private val WITH_SCALE = Regex("""(?<![\d.])($NUMBER)\s*([wWkK万])(\d(?!\d))?(?![a-zA-Z\d])""")
    private val CHINESE_SCALED = Regex("""$CHINESE(?:多)?""")
    private val BARE = Regex("""(?<![\d.:：/\-a-zA-Z])($NUMBER)(?![\d.:：/\-a-zA-Z])""")

    private val MONEY_BEFORE =
        Regex("""(?:退|转|付|给|还|欠|扣|补|借|打|发|收|赔|价|费|款|钱|薪|资|金|共|是|要|剩|差|少|交)[^\d，。,.!?！？\n]{0,5}$""")
    private val MONEY_AFTER =
        Regex("""^\s*(?:的)?(?:押金|定金|订金|工资|薪水|学费|会费|余额|货款|退款|房租|违约金|退|转|还给|给你|给我|打给|打到)""")
    private val OTHER_UNIT_AFTER =
        Regex("""^\s*(?:年|月|日|号|点|时|分|秒|天|周|个|人|次|楼|室|栋|层|平|米|%|％|岁|单|份|件|张|条|页|节|课|斤|位|度|路|小时|期|届|级|班|组|排|座|床|公里)""")
    private val CHINESE_OTHER_UNIT =
        Regex("""^\s*(?:年|月|日|号|点|天|周|个|人|次|楼|室|层|米|岁|单|份|件|张|条|页|节|课|斤|位|度|路|小时|分之|公里|里|字|种|倍)""")
    private val APPROXIMATE_BEFORE = Regex("""(?:大概|大约|差不多|约|左右)\s*$""")

    fun parse(text: String): List<AmountMention> {
        val found = mutableListOf<AmountMention>()

        fun add(match: MatchResult, value: BigDecimal?, approximate: Boolean = false) {
            if (value == null || value <= BigDecimal.ZERO || value > MAX_AMOUNT) return
            val span = TextSpan(match.range.first, match.range.last + 1)
            if (found.any { it.span.overlaps(span) }) return
            val rough =
                approximate ||
                    APPROXIMATE_BEFORE.containsMatchIn(text.substring(0, span.start)) ||
                    text.startsWith("左右", span.end)
            found += AmountMention(span, value.toMoney(), match.value.trim(), rough)
        }

        SYMBOL_FIRST.findAll(text).forEach { match ->
            add(match, scaled(match.groupValues[1], match.groupValues[2]))
        }
        WITH_CURRENCY.findAll(text).forEach { match ->
            val (number, scale, extra, more) = match.destructured
            add(match, scaled(number, scale, extra), approximate = more.isNotEmpty())
        }
        WITH_SCALE.findAll(text).forEach { match ->
            val (number, scale, extra) = match.destructured
            if (!CHINESE_OTHER_UNIT.containsMatchIn(text.substring(match.range.last + 1))) {
                add(match, scaled(number, scale, extra))
            }
        }
        CHINESE_SCALED.findAll(text).forEach { match ->
            // 没有单位的中文数字，至少要到「百」，且后面不是别的量词。
            val body = match.value.removeSuffix("多")
            val after = text.substring(match.range.last + 1)
            // 开头必须是数，否则「千万别忘了」会被当成一千万。
            val startsWithDigit = body.first() !in "百千万"
            if (startsWithDigit && body.any { it in "百千万" } && !CHINESE_OTHER_UNIT.containsMatchIn(after)) {
                add(match, ChineseNumber.parse(body)?.toBigDecimal(), approximate = match.value.endsWith("多"))
            }
        }
        BARE.findAll(text).forEach { match ->
            val digits = match.value.filter(Char::isDigit)
            val before = text.substring(0, match.range.first)
            val after = text.substring(match.range.last + 1)
            val plausible = digits.length in 2..7 && !OTHER_UNIT_AFTER.containsMatchIn(after)
            val aboutMoney = MONEY_BEFORE.containsMatchIn(before) || MONEY_AFTER.containsMatchIn(after)
            if (plausible && aboutMoney) add(match, ChineseNumber.parseAny(match.value))
        }
        return found.sortedBy { it.span.start }
    }

    private fun scaled(number: String, scale: String, extra: String = ""): BigDecimal? {
        val base = ChineseNumber.parseAny(number) ?: return null
        val factor =
            when (scale) {
                "万", "w", "W" -> 10_000L
                "千", "k", "K" -> 1_000L
                "百" -> 100L
                else -> 1L
            }
        val tail = extra.takeIf(String::isNotEmpty)?.let(ChineseNumber::parseAny) ?: BigDecimal.ZERO
        // 「2万5」是 25000：末位数字的单位是前面单位的十分之一。
        return base * BigDecimal.valueOf(factor) + tail * BigDecimal.valueOf(factor / 10)
    }

    private fun BigDecimal.toMoney(): Money = Money.yuan(setScale(2, RoundingMode.HALF_UP))

    private val MAX_AMOUNT = BigDecimal.valueOf(100_000_000)
}
