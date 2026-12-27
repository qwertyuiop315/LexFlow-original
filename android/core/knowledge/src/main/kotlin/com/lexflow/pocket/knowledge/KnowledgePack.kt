package com.lexflow.pocket.knowledge

import java.time.LocalDate
import java.time.temporal.ChronoUnit
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
data class Law(
    val id: String,
    val title: String,
    val issuer: String,
    val number: String? = null,
    val kind: String,
    @SerialName("effective_from") val effectiveFrom: String,
    val status: String,
    val url: String,
    val sha256: String,
    @SerialName("retrieved_at") val retrievedAt: String,
    /** 需要告诉用户的来历，如「官网只有修改前的全文，已用修改决定核对」。 */
    val note: String? = null,
)

/** 一条法规条文。[text] 是从官网快照逐字抽取的原文，[plain] 是帮助理解的解释，界面上分开标明。 */
@Serializable
data class Article(val id: String, val law: String, val label: String, val text: String, val plain: String)

@Serializable
data class Channel(
    val id: String,
    val title: String,
    val phone: String? = null,
    val url: String? = null,
    val scope: String,
    val prepare: List<String> = emptyList(),
    val cost: String,
    val note: String? = null,
    @SerialName("source_url") val sourceUrl: String,
)

@Serializable
private data class LawFile(
    val version: String,
    @SerialName("checked_at") val checkedAt: String,
    @SerialName("review_after_days") val reviewAfterDays: Int,
    val laws: List<Law>,
    val articles: List<Article>,
)

@Serializable
private data class ChannelFile(val channels: List<Channel>)

/** 法规、办理渠道和剧本的集合。随安装包附带，离线可用；联网时可以换成服务端下发的新版本。 */
class KnowledgePack private constructor(
    val version: String,
    val checkedAt: LocalDate,
    private val reviewAfterDays: Int,
    laws: List<Law>,
    articles: List<Article>,
    channels: List<Channel>,
    val playbooks: List<Playbook>,
) {
    private val laws = laws.associateBy { it.id }
    private val articles = articles.associateBy { it.id }
    private val channels = channels.associateBy { it.id }

    val articleCount: Int get() = articles.size
    val lawList: List<Law> get() = laws.values.toList()

    fun article(id: String): Article? = articles[id]

    fun lawOf(article: Article): Law = laws.getValue(article.law)

    fun articlesOf(law: Law): List<Article> = articles.values.filter { it.law == law.id }

    fun channel(id: String): Channel? = channels[id]

    fun playbook(id: String): Playbook? = playbooks.find { it.id == id }

    /** 引用格式，如「《中华人民共和国民法典》第七百零三条」。 */
    fun cite(id: String): String? = articles[id]?.let { "《${lawOf(it).title}》${it.label}" }

    /** 距上次核对太久时提醒用户，法规可能已经修改。 */
    fun needsReview(today: LocalDate): Boolean = ChronoUnit.DAYS.between(checkedAt, today) > reviewAfterDays

    /** 按聊天内容猜是哪类事。得分太低就归到「其他」，由用户自己选。 */
    fun suggestPlaybook(text: String): Playbook {
        val best = playbooks.maxByOrNull { score(it, text) }
        return if (best != null && score(best, text) >= CONFIDENT) best else playbooks.first { it.id == GENERAL }
    }

    private fun score(playbook: Playbook, text: String): Int = playbook.keywords.filter { it.text in text }.sumOf { it.weight }

    /** 找出断掉的引用。加载时检查一次，剧本写错了当场就能发现。 */
    private fun brokenReferences(): List<String> =
        playbooks.flatMap { book ->
            val lawIds =
                book.elements.flatMap { it.laws } + book.positions.flatMap { it.laws } + book.options.flatMap { it.laws } + book.timeLimits.flatMap { it.laws }
            val elementIds = book.elements.map { it.id }.toSet()
            lawIds.filter { it !in articles }.map { "${book.id} 引用了不存在的条文 $it" } +
                book.options.mapNotNull { it.channel }.filter { it !in channels }.map { "${book.id} 引用了不存在的渠道 $it" } +
                book.options.mapNotNull { it.draft }.filter { book.draft(it) == null }.map { "${book.id} 引用了不存在的文稿 $it" } +
                book.replies.mapNotNull { it.suggest }.filter { book.option(it) == null }.map { "${book.id} 建议了不存在的办法 $it" } +
                book.positions.flatMap { it.requires }.filter { it !in elementIds }.map { "${book.id} 的要求依赖不存在的要件 $it" }
        }

    companion object {
        const val GENERAL = "other"
        private const val CONFIDENT = 3
        private val PLAYBOOK_IDS = listOf("rent-deposit", "wage", "refund", "prepaid-card", "loan", GENERAL)
        private val JSON = Json { ignoreUnknownKeys = true }

        /** [read] 按相对路径读出知识包里的一个文件。 */
        fun load(read: (String) -> String): KnowledgePack {
            val laws = JSON.decodeFromString<LawFile>(read("laws.json"))
            val channels = JSON.decodeFromString<ChannelFile>(read("channels.json"))
            val playbooks = PLAYBOOK_IDS.map { JSON.decodeFromString<Playbook>(read("playbooks/$it.json")) }
            val pack =
                KnowledgePack(
                    laws.version, LocalDate.parse(laws.checkedAt), laws.reviewAfterDays, laws.laws, laws.articles, channels.channels, playbooks,
                )
            val broken = pack.brokenReferences()
            require(broken.isEmpty()) { broken.joinToString("；") }
            return pack
        }
    }
}
