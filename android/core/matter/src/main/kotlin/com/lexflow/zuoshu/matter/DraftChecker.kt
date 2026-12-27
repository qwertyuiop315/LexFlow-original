package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.KnowledgePack
import com.lexflow.zuoshu.language.AmountParser
import com.lexflow.zuoshu.language.DueDateParser
import com.lexflow.zuoshu.model.Certainty
import com.lexflow.zuoshu.model.Day
import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.TextSpan

enum class Severity { MUST_FIX, WARNING }

/** 文稿里一处有问题的地方。[span] 用来在界面上标出来。 */
data class Finding(val span: TextSpan, val severity: Severity, val message: String)

/**
 * 发出之前核对文稿。
 *
 * 不管稿子是模板生成、用户改过，还是大模型润色过，都走同一道检查：
 * 金额和日期要在记录里找得到，法条要在法规库里查得到，没填的空和危险的话要标出来。
 */
class DraftChecker(private val pack: KnowledgePack) {
    fun check(text: String, matter: Matter, today: Day): List<Finding> =
        (blanks(text) + amounts(text, matter) + dates(text, matter, today) + laws(text) + risks(text)).sortedBy { it.span.start }

    private fun blanks(text: String): List<Finding> =
        BLANK.findAll(text).map { Finding(it.span(), Severity.WARNING, "画横线的地方还没填，打印出来手写也行") }.toList()

    private fun amounts(text: String, matter: Matter): List<Finding> {
        val known =
            buildSet {
                addAll(listOfNotNull(matter.amount, matter.outstanding, matter.received))
                matter.promises.mapNotNullTo(this) { it.amount }
                matter.payments.mapTo(this) { it.amount }
                sources(matter).flatMapTo(this) { AmountParser.parse(it).map { mention -> mention.money } }
            }
        return AmountParser.parse(withoutLawText(text)).filter { it.money !in known && it.money != Money.ZERO }
            .map { Finding(it.span, Severity.WARNING, "记录里没有出现过 ${it.money}，请核对") }
    }

    private fun dates(text: String, matter: Matter, today: Day): List<Finding> {
        val known =
            buildSet {
                add(today)
                matter.promises.mapNotNullTo(this) { it.due }
                matter.promises.mapNotNullTo(this) { it.saidAt?.toLocalDate() }
                matter.payments.mapTo(this) { it.on }
                matter.actions.mapTo(this) { it.on }
                matter.replies.mapTo(this) { it.receivedOn }
                matter.evidence.mapNotNullTo(this) { it.happenedAt?.toLocalDate() }
                addAll(matter.dates.values)
                sources(matter).flatMapTo(this) { source -> DueDateParser.parse(source, today).mapNotNull { it.due?.date } }
            }
        return DueDateParser.parse(withoutLawText(text), today)
            .filter { mention -> CALENDAR_DATE.containsMatchIn(mention.phrase) && mention.due?.certainty == Certainty.EXACT }
            // 将来的日期是我方给出的期限，用户自己定，不算记录里没有的事实。
            .filter { mention -> mention.due!!.date < today && mention.due!!.date !in known }
            .map { Finding(it.span, Severity.WARNING, "记录里没有出现过「${it.phrase}」这个日期，请核对") }
    }

    private fun laws(text: String): List<Finding> =
        CITATION.findAll(text).mapNotNull { match ->
            val title = match.groupValues[1]
            val law = pack.lawList.find { it.title == title || it.title.removePrefix(FULL_NAME) == title.removePrefix(FULL_NAME) }
            val labels = ARTICLE.findAll(match.groupValues[2]).map { it.value }.toList()
            val missing = labels.filter { label -> law == null || pack.articlesOf(law).none { it.label == label } }
            when {
                law == null && LAW_TITLE.containsMatchIn(title) -> Finding(match.span(), Severity.MUST_FIX, "法规库里查不到《$title》，不能引用")
                law != null && missing.isNotEmpty() -> Finding(match.span(), Severity.MUST_FIX, "法规库里没有《$title》${missing.first()}，请核对条号")
                else -> null
            }
        }.toList()

    private fun risks(text: String): List<Finding> =
        RISKS.flatMap { (pattern, message) -> pattern.findAll(text).map { Finding(it.span(), Severity.MUST_FIX, message) } }

    private fun sources(matter: Matter): List<String> =
        matter.evidence.mapNotNull { it.text } + matter.replies.map { it.text } + matter.promises.mapNotNull { it.quote }

    /** 引用的法条里也有金额和期限，不参与核对。长度不变，位置才对得上。 */
    private fun withoutLawText(text: String): String = CITATION.replace(text) { "　".repeat(it.value.length) }

    private fun MatchResult.span() = TextSpan(range.first, range.last + 1)

    private companion object {
        const val FULL_NAME = "中华人民共和国"
        val BLANK = Regex("""[＿_]{2,}(?:[ 　]*[年月][ 　]*[＿_]{2,})*""")
        val CITATION = Regex("""《([^《》]{2,60})》((?:\s*(?:第[零一二三四五六七八九十百千0-9]+条(?:之[一二三四五])?)[、和及]?)*)""")
        val ARTICLE = Regex("""第[零一二三四五六七八九十百千0-9]+条(?:之[一二三四五])?""")
        val LAW_TITLE = Regex("""(?:法|法典|条例|办法|规定|解释|规则)(?:（.*）)?$""")
        val CALENDAR_DATE = Regex("""月.*[日号]|[./-]""")
        val RISKS =
            listOf(
                Regex("""弄死|打断|砍(?:了|死|你)|找人(?:收拾|弄|堵|打)|(?:上门|去你家)[^，。]{0,4}(?:闹|堵)|你(?:给我)?等着瞧?|不得好死""") to
                    "这句话像在威胁人，可能违法，也会让自己从有理变成没理",
                Regex("""(?:不给|不退|不还|否则|不然)[^。！？\n]{0,16}(?:曝光|挂(?:到)?网上|发(?:到)?(?:网上|朋友圈|抖音|微博)|告诉你(?:家人|单位|老板|同事))|人肉""") to
                    "拿曝光去要钱，可能被认定为敲诈勒索。可以说会通过调解、投诉或起诉来处理",
                Regex("""骗子|傻[逼子瓜]|垃圾|不要脸|畜生|王八|去死|滚""") to "骂人的话发出去就成了对方手里的材料，建议删掉",
            )
    }
}
