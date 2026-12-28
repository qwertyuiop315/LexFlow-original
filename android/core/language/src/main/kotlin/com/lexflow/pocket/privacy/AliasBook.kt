package com.lexflow.pocket.privacy

import java.text.Normalizer
import kotlinx.serialization.Serializable

/**
 * 占位符对照表。原文只留在手机上，出手机的文字里只有「【手机号_001】」这样的占位符。
 *
 * 同一件事里，同一个号码始终对应同一个占位符，收到回复后可以原样换回来。
 */
@Serializable
class AliasBook(private val aliases: MutableMap<String, String> = linkedMapOf()) {
    val entries: Map<String, String> get() = aliases

    fun mask(text: String, names: Collection<String> = emptyList()): String = mask(text, names.associateWith { SensitiveKind.PERSON })

    /** [known] 见 [SensitiveScanner.scan]。 */
    fun mask(text: String, known: Map<String, SensitiveKind>): String {
        val result = StringBuilder()
        var from = 0
        SensitiveScanner.scan(text, known).forEach { found ->
            result.append(text, from, found.span.start).append(aliasOf(found.kind, found.value))
            from = found.span.end
        }
        return result.append(text, from, text.length).toString()
    }

    /** 把占位符换回原文。认不得的占位符原样留着，不猜。 */
    fun restore(text: String): String {
        val originals = aliases.entries.associate { (value, alias) -> alias to value }
        return PLACEHOLDER.replace(text) { match -> originals[match.value] ?: match.value }
    }

    private fun aliasOf(kind: SensitiveKind, value: String): String =
        aliases.getOrPut(value) {
            val used = aliases.values.count { it.startsWith("【${kind.prefix}_") }
            "【${kind.prefix}_${(used + 1).toString().padStart(3, '0')}】"
        }

    companion object {
        /** 序号只认三到四位，把整个号码写进占位符的不算。 */
        val PLACEHOLDER = Regex("""【(?:${SensitiveKind.entries.joinToString("|") { it.prefix }})_[0-9]{3,4}】""")
    }
}

/** 发送前的最后检查：文字里还有没有没处理的号码。规则与电脑端的 outbound_guard 一致。 */
object OutboundCheck {
    private val RULES =
        listOf(
            "身份证号" to Regex("""(?<![0-9])[0-9]{17}[0-9Xx](?![0-9Xx])"""),
            "手机号" to Regex("""(?<![0-9])1[3-9][0-9][ -]?[0-9]{4}[ -]?[0-9]{4}(?![0-9])"""),
            "带标签的号码" to
                Regex("""(?:身份证|手机号|联系电话|联系方式|固定电话)(?:号码|码|号)?\s*[为是:]?\s*(?!(?:19|20)[0-9]{2}\s*[-./年])\+?\(?[0-9][0-9*Xx() -]{5,}"""),
            "固定电话" to Regex("""(?<![0-9.-])0[0-9]{2,3}[ -][0-9]{7,8}(?![0-9])"""),
            // 62 开头的是银联卡，前面没写「卡号」也算。
            "银行账号" to
                Regex(
                    """(?:银行账号|银行账户|银行卡号|银行卡|账户|账号|卡号)\s*[为是:]?\s*[0-9](?:[ -]?[0-9]){11,23}""" +
                        """|(?<![0-9])62[0-9]{2}(?:[ -]?[0-9]{4}){3}(?:[ -]?[0-9]{1,3})?(?![0-9])""",
                ),
        )

    /** 返回还露在外面的号码类别，不返回号码本身；空列表表示可以发。 */
    fun exposed(texts: Iterable<String>): List<String> =
        texts
            .flatMap { text ->
                val cleaned = AliasBook.PLACEHOLDER.replace(Normalizer.normalize(text, Normalizer.Form.NFKC), " ")
                RULES.filter { (_, pattern) -> pattern.containsMatchIn(cleaned) }.map { it.first }
            }.distinct()
}
