package com.lexflow.pocket.privacy

import com.lexflow.pocket.model.TextSpan
import java.time.DateTimeException
import java.time.LocalDate

/** 敏感信息的类别。[prefix] 用在占位符里，与电脑端保持一致，两端才能互相认得。 */
enum class SensitiveKind(val prefix: String) {
    ID_CARD("身份证号"),
    PASSPORT("护照号码"),
    BANK_CARD("银行卡"),
    BANK_ACCOUNT("银行账户"),
    MOBILE("手机号"),
    LANDLINE("固定电话"),
    EMAIL("邮箱"),
    WECHAT("微信号"),
    ADDRESS("地址"),
    PERSON("自然人"),
}

data class SensitiveSpan(val span: TextSpan, val kind: SensitiveKind, val value: String)

/**
 * 在文字里找出不该随便给别人看的内容。号码类带校验位核对，减少误伤普通数字。
 *
 * 截图常把最后一行切掉，号码只露出大半截；认字也可能认错一位，校验就过不了。
 * 这样的号码差一两位就能补全，所以格式对得上的一样要遮。
 */
object SensitiveScanner {
    private class Rule(val kind: SensitiveKind, pattern: String, val group: Int = 0, val valid: (String) -> Boolean = { true }) {
        val regex = Regex(pattern, RegexOption.IGNORE_CASE)
    }

    /** 号码分段写时中间的空格或短横；空隙有时会被认成一个点。 */
    private const val GAP = """[ .·-]?"""

    /** 街道或小区的名字。「知道」「味道」里的「道」不是路名。 */
    private const val PLACE = """[\u4e00-\u9fff]{1,10}(?:路|街|(?<![知难报味])道|巷|弄|胡同|小区|花园|公寓|苑|村|家园|大厦|宿舍)"""
    private const val DOOR = """[0-9a-z一二三四五六七八九十-]{1,6}(?:号楼|号|弄|栋|幢|座|单元|楼|层|室|房)"""

    /** 顺序即优先级：位置重叠时先命中的算数。 */
    private val RULES =
        listOf(
            Rule(SensitiveKind.ID_CARD, """(?<![0-9x])[0-9]{17}[0-9x](?![0-9])""", valid = ::validIdCard),
            Rule(SensitiveKind.ID_CARD, """(?<![0-9])[0-9]{6}$GAP(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])$GAP(?:[0-9]{3}[0-9x]|[0-9]{0,3})(?![0-9x])"""),
            Rule(SensitiveKind.PASSPORT, """(?<![a-z0-9])[egdsp][0-9]{8}(?![a-z0-9])"""),
            Rule(SensitiveKind.MOBILE, """(?<![0-9])1[3-9][0-9]$GAP[0-9]{4}$GAP[0-9]{2,4}(?![0-9])"""),
            Rule(SensitiveKind.EMAIL, """[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*"""),
            Rule(SensitiveKind.BANK_CARD, """(?<![0-9x])(?:[0-9]$GAP){12,18}[0-9](?![0-9x])""", valid = ::validBankCard),
            // 62 开头的是银联卡。
            Rule(SensitiveKind.BANK_CARD, """(?<![0-9])62[0-9]{2}(?:$GAP[0-9]{4}){2,3}(?:$GAP[0-9]{1,3})?(?![0-9])"""),
            Rule(SensitiveKind.BANK_ACCOUNT, """(?:账户|账号|帐户|帐号|卡号)[：:是为\s]*([0-9][0-9 -]{10,28}[0-9])""", group = 1),
            Rule(SensitiveKind.LANDLINE, """(?<![0-9.])0[0-9]{2,3}[- ]?[0-9]{7,8}(?:[-转x][0-9]{1,6})?(?![0-9])"""),
            Rule(SensitiveKind.WECHAT, """(?:微信|vx|wx|威信)(?:号|id)?[：:是为\s]*([a-z][-_a-z0-9]{5,19})""", group = 1),
            Rule(
                SensitiveKind.ADDRESS,
                """(?:[\u4e00-\u9fff]{2,8}(?:省|自治区|市|区|县|镇))?$PLACE$DOOR(?:(?:$PLACE)?$DOOR)*(?:[0-9]{2,5}(?![0-9元块]))?""",
            ),
            Rule(SensitiveKind.ADDRESS, """[0-9]{1,3}(?:号楼|栋|幢|座)(?:[0-9一二三四五六七八九十]{1,3}单元)?[0-9]{2,5}(?:室|房)?"""),
        )

    /** [names] 是已经知道的称呼，如聊天标题、群昵称。 */
    fun scan(text: String, names: Collection<String> = emptyList()): List<SensitiveSpan> = scan(text, names.associateWith { SensitiveKind.PERSON })

    /** [known] 是已经知道、光看写法认不出来的内容，如称呼、用户在设置里填的住址。 */
    fun scan(text: String, known: Map<String, SensitiveKind>): List<SensitiveSpan> {
        val found = mutableListOf<SensitiveSpan>()

        fun add(range: IntRange, kind: SensitiveKind) {
            val span = TextSpan(range.first, range.last + 1)
            if (found.none { it.span.overlaps(span) }) found += SensitiveSpan(span, kind, text.substring(span.start, span.end))
        }

        // 稿子排版时会去掉空格，所以有没有空格都算同一个。
        fun find(words: List<Map.Entry<String, SensitiveKind>>) =
            words.sortedByDescending { it.key.length }.forEach { (word, kind) ->
                Regex(word.trim().split(BLANKS).joinToString("""\s*""") { Regex.escape(it) }).findAll(text).forEach { add(it.range, kind) }
            }
        // 整段写明的联系方式和住址先占住，免得规则只认出中间一截；称呼短，放在最后，不去拆开号码和地址。
        val (names, others) = known.entries.filter { it.key.trim().length >= 2 }.partition { it.value == SensitiveKind.PERSON }
        find(others)
        RULES.forEach { rule ->
            rule.regex.findAll(text).forEach { match ->
                val group = match.groups[rule.group]
                if (group != null && rule.valid(group.value)) add(group.range.first + leadIn(rule.kind, group.value)..group.range.last, rule.kind)
            }
        }
        find(names)
        return found.sortedBy { it.span.start }
    }

    /** 「我住南山区…」里，「我住」不是地址的一部分。 */
    private fun leadIn(kind: SensitiveKind, value: String): Int =
        if (kind == SensitiveKind.ADDRESS) LEAD_IN.find(value)?.value?.length ?: 0 else 0

    private fun validIdCard(value: String): Boolean {
        val year = value.substring(6, 10).toInt()
        val birthday =
            try {
                LocalDate.of(year, value.substring(10, 12).toInt(), value.substring(12, 14).toInt())
            } catch (_: DateTimeException) {
                return false
            }
        val sum = ID_WEIGHTS.withIndex().sumOf { (index, weight) -> (value[index] - '0') * weight }
        return birthday.year in 1900..2100 && "10X98765432"[sum % 11] == value.last().uppercaseChar()
    }

    /** 银行卡号的 Luhn 校验。 */
    private fun validBankCard(value: String): Boolean {
        val digits = value.filter(Char::isDigit)
        val sum =
            digits.reversed().withIndex().sumOf { (index, char) ->
                val digit = char - '0'
                if (index % 2 == 0) digit else (digit * 2).let { if (it > 9) it - 9 else it }
            }
        return digits.length in 13..19 && sum % 10 == 0
    }

    private val BLANKS = Regex("""\s+""")
    private val LEAD_IN = Regex("""^(?:我们|你们|地址|[我你他她家就是住在到去寄送搬来的从租了这那把给于])+(?=[\u4e00-\u9fff]{2})""")
    private val ID_WEIGHTS = intArrayOf(7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
}
