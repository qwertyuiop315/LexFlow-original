package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Law
import com.lexflow.pocket.language.AmountParser
import com.lexflow.pocket.language.ChineseNumber
import com.lexflow.pocket.language.DueDateParser
import com.lexflow.pocket.model.Certainty
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.TextSpan
import com.lexflow.pocket.model.Verdict
import java.math.BigDecimal

enum class Severity { MUST_FIX, WARNING }

/** 文稿里一处有问题的地方。[span] 用来在界面上标出来。 */
data class Issue(val span: TextSpan, val severity: Severity, val message: String)

/**
 * 发出之前核对文稿。
 *
 * 不管稿子是模板生成、用户改过，还是大模型润色过，都走同一道检查：
 * 金额和日期要在记录里找得到，法条要在法规库里查得到，没填的空和危险的话要标出来，
 * 鉴别结果也不能说得比实际更满。
 */
class DraftChecker(private val pack: KnowledgePack) {
    fun check(text: String, matter: Matter, today: Day): List<Issue> =
        (blanks(text) + amounts(text, matter) + dates(text, matter, today) + laws(text) + risks(text) + overclaims(text, matter)).sortedBy { it.span.start }

    private fun blanks(text: String): List<Issue> =
        BLANK.findAll(text).map { Issue(it.span(), Severity.WARNING, "画横线的地方还没填，打印出来手写也行") }.toList()

    private fun amounts(text: String, matter: Matter): List<Issue> {
        val known =
            buildSet {
                matter.facts.keys.mapNotNullTo(this, matter::money)
                sources(matter).flatMapTo(this) { AmountParser.parse(it).map { mention -> mention.money } }
            }
        return AmountParser.parse(withoutLawText(text)).filter { it.money !in known && it.money != Money.ZERO }
            .map { Issue(it.span, Severity.WARNING, "记录里没有出现过 ${it.money}，请核对") }
    }

    private fun dates(text: String, matter: Matter, today: Day): List<Issue> {
        val known =
            buildSet {
                add(today)
                matter.facts.keys.mapNotNullTo(this, matter::day)
                matter.actions.mapTo(this) { it.on }
                matter.replies.mapTo(this) { it.receivedOn }
                matter.evidence.mapNotNullTo(this) { it.happenedAt?.toLocalDate() }
                sources(matter).flatMapTo(this) { source -> DueDateParser.parse(source, today).mapNotNull { it.due?.date } }
            }
        return DueDateParser.parse(withoutLawText(text), today)
            .filter { mention -> CALENDAR_DATE.containsMatchIn(mention.phrase) && mention.due?.certainty == Certainty.EXACT }
            // 将来的日期是我方给出的期限，用户自己定，不算记录里没有的事实。
            .filter { mention -> mention.due!!.date < today && mention.due!!.date !in known }
            .map { Issue(it.span, Severity.WARNING, "记录里没有出现过「${it.phrase}」这个日期，请核对") }
    }

    private fun laws(text: String): List<Issue> = quoted(text) + unquoted(text)

    /** 写了书名号的：整部查不到不行，条号查不到也不行。 */
    private fun quoted(text: String): List<Issue> =
        CITATION.findAll(text).mapNotNull { match ->
            val title = match.groupValues[1]
            val law = pack.lawList.find { it.title.removePrefix(FULL_NAME) == title.removePrefix(FULL_NAME) }
            if (law == null && LAW_TITLE.containsMatchIn(title)) unknown(match, "《$title》") else law?.let { missing(match, it, match.groupValues[2]) }
        }.toList()

    /** 没写书名号、但点了条号的：「民法典第一千零一十九条」照样要查。说「该法第几条」的，看不出是哪一部，提醒核对。 */
    private fun unquoted(text: String): List<Issue> =
        BARE.findAll(CITATION.replace(text) { "　".repeat(it.value.length) }).mapNotNull { match ->
            val name = match.groupValues[1]
            val law = pack.lawList.filter { name.endsWith(it.title.removePrefix(FULL_NAME)) }.maxByOrNull { it.title.length }
            when {
                law != null -> missing(match, law, match.groupValues[2])
                POINTER.containsMatchIn(name) -> Issue(match.span(), Severity.WARNING, "没写清是哪部法律的第几条，核对不了")
                STATUTE.containsMatchIn(name) -> unknown(match, "这部法律")
                else -> null
            }
        }.toList()

    private fun unknown(match: MatchResult, name: String) = Issue(match.span(), Severity.MUST_FIX, "法规库里查不到$name，不能引用")

    /** 条号写成中文数字还是阿拉伯数字都一样；第几款、第几项不查，库里只到条。 */
    private fun missing(match: MatchResult, law: Law, cited: String): Issue? {
        val known = pack.articlesOf(law).map { number(it.label) }
        val label = ARTICLE.findAll(cited).map { it.value }.firstOrNull { number(it) !in known } ?: return null
        return Issue(match.span(), Severity.MUST_FIX, "法规库里没有《${law.title.removePrefix(FULL_NAME)}》${label.filterNot(Char::isWhitespace)}，请核对条号")
    }

    private fun number(label: String): Pair<BigDecimal?, String> = checkNotNull(ARTICLE.find(label)).let { ChineseNumber.parseAny(it.groupValues[1]) to it.groupValues[2] }

    private fun risks(text: String): List<Issue> =
        RISKS.flatMap { (pattern, message) -> pattern.findAll(text).map { Issue(it.span(), Severity.MUST_FIX, message) } }

    /** 手机上只是初查。没有写明是 AI 的依据时，把话说死会让自己从有理变成没理。 */
    private fun overclaims(text: String, matter: Matter): List<Issue> {
        val certain = matter.finding?.verdict == Verdict.DECLARED
        return FORENSIC.findAll(text).map { Issue(it.span(), Severity.MUST_FIX, "这是手机上的初查，不是司法鉴定，不能这么写") }.toList() +
            if (certain) emptyList() else SURE.findAll(text).map { Issue(it.span(), Severity.WARNING, "目前没有写明是 AI 的依据，说成「疑似」更稳妥") }.toList()
    }

    private fun sources(matter: Matter): List<String> =
        matter.evidence.mapNotNull { it.text } + matter.replies.map { it.text } + matter.facts.values

    /** 引用的法条里也有金额和期限，不参与核对。长度不变，位置才对得上。 */
    private fun withoutLawText(text: String): String = CITATION.replace(text) { "　".repeat(it.value.length) }

    private fun MatchResult.span() = TextSpan(range.first, range.last + 1)

    private companion object {
        const val FULL_NAME = "中华人民共和国"
        val BLANK = Regex("""[＿_]{2,}(?:[ 　]*[年月][ 　]*[＿_]{2,})*""")
        const val NUMBER = "[零〇一二两三四五六七八九十百千0-9]+"
        const val ARTICLES = """((?:\s*第\s*$NUMBER\s*条(?:之[一二三四五])?(?:第${NUMBER}款)?(?:第[（(]?${NUMBER}[）)]?项)?[、和及，]?)%s)"""
        val CITATION = Regex("《([^《》]{2,60})》" + ARTICLES.format("*"))
        val BARE = Regex("([\\u4e00-\\u9fa5（）]{1,40}(?:法典|法|条例|办法|规定|解释|规则|意见))的?" + ARTICLES.format("+"))
        val ARTICLE = Regex("""第\s*($NUMBER)\s*条(之[一二三四五])?""")
        val POINTER = Regex("""(?:该|本|同|此|上述|前述|这部|有关|相关)(?:法典|法|条例|办法|规定|解释)$""")
        val STATUTE = Regex("""(?<![方办说做看想手书])(?:法典|法|条例)$""")
        val LAW_TITLE = Regex("""(?:法|法典|条例|办法|规定|解释|规则)(?:（.*）)?$""")
        val CALENDAR_DATE = Regex("""月.*[日号]|[./-]""")
        val FORENSIC = Regex("""经(?:过)?(?:专业|权威|司法)?鉴定|鉴定(?:结论|意见|报告)|百分之?百(?:是|确定)|铁证""")
        val SURE = Regex("""(?<!疑似|可能|怀疑)(?:就|确实|明显|肯定|确定|必定|显然|绝对)(?:是|系|为)[^。，,\n]{0,8}(?:AI|人工智能|合成|伪造|造假|假的)""")
        val RISKS =
            listOf(
                Regex("""弄死|打断|砍(?:了|死|你)|找人(?:收拾|弄|堵|打)|(?:上门|去你家)[^，。]{0,4}(?:闹|堵)|你(?:给我)?等着瞧?|不得好死""") to
                    "这句话像在威胁人，可能违法，也会让自己从有理变成没理",
                Regex("""(?:不给|不退|不还|不赔|否则|不然)[^。！？\n]{0,16}(?:曝光|挂(?:到)?网上|发(?:到)?(?:网上|朋友圈|抖音|微博)|告诉你(?:家人|单位|老板|同事))|人肉""") to
                    "拿曝光去要钱，可能被认定为敲诈勒索。可以说会通过投诉、调解或起诉来处理",
                Regex("""骗子|傻[逼子瓜]|垃圾|不要脸|畜生|王八|去死|滚""") to "骂人的话发出去就成了对方手里的材料，建议删掉",
            )
    }
}
