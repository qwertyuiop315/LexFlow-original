package com.lexflow.pocket.knowledge

import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.Verdict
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

/**
 * 一条法规条文。[text] 是从官网快照逐字抽取的原文，[plain] 是帮助理解的解释，界面上分开标明。
 * [asked] 是普通人碰到这件事会怎么问，只用来找条文，不显示。
 */
@Serializable
data class Article(val id: String, val law: String, val label: String, val text: String, val plain: String, val asked: List<String> = emptyList())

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

/**
 * 一个公开发布的真实案例。
 *
 * [holding] 是从官网快照逐字摘录的裁判观点，[lesson] 是我们写的、对用户有什么启发，界面上分开标明。
 */
@Serializable
data class Precedent(
    val id: String,
    val title: String,
    val issuer: String,
    /** 官网没有写案号的为空。 */
    val number: String? = null,
    @SerialName("published_on") val publishedOn: String,
    val url: String,
    val facts: String,
    val holding: String,
    val result: String,
    val lesson: String,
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

@Serializable
private data class CaseFile(val cases: List<Precedent>)

/** 剧本清单，顺序就是界面上的默认顺序。[general] 是哪类都不像时用的那个。 */
@Serializable
private data class PlaybookIndex(val general: String, val playbooks: List<String>)

/** 法规、案例、办理渠道和剧本的集合。随安装包附带，离线可用；联网时可以换成服务端下发的新版本，多一类处境不用更新应用。 */
class KnowledgePack private constructor(
    val version: String,
    val checkedAt: LocalDate,
    private val reviewAfterDays: Int,
    laws: List<Law>,
    articles: List<Article>,
    channels: List<Channel>,
    cases: List<Precedent>,
    val playbooks: List<Playbook>,
    private val generalId: String,
) {
    private val laws = laws.associateBy { it.id }
    private val articles = articles.associateBy { it.id }
    private val channels = channels.associateBy { it.id }
    private val cases = cases.associateBy { it.id }

    val articleCount: Int get() = articles.size
    val lawList: List<Law> get() = laws.values.toList()

    fun article(id: String): Article? = articles[id]

    fun lawOf(article: Article): Law = laws.getValue(article.law)

    fun articlesOf(law: Law): List<Article> = articles.values.filter { it.law == law.id }

    val caseList: List<Precedent> get() = cases.values.toList()

    fun case(id: String): Precedent? = cases[id]

    fun channel(id: String): Channel? = channels[id]

    fun playbook(id: String): Playbook? = playbooks.find { it.id == id }

    /** 和这类处境相近的真实案例。 */
    fun casesOf(playbook: Playbook): List<Precedent> = playbook.cases.map(cases::getValue)

    /** 引用格式，如「《中华人民共和国民法典》第七百零三条」。 */
    fun cite(id: String): String? = articles[id]?.let { "《${lawOf(it).title}》${it.label}" }

    /** 距上次核对太久时提醒用户，法规可能已经修改。 */
    fun needsReview(today: LocalDate): Boolean = ChronoUnit.DAYS.between(checkedAt, today) > reviewAfterDays

    /** 哪类都不像，或者只想弄清真假时用的剧本。 */
    val general: Playbook get() = playbooks.first { it.id == generalId }

    /** 按内容猜可能是哪类处境，像的排前面。只排序不替用户选；都不像时，把「只想弄清真假」排第一。 */
    fun rank(text: String, media: Media, ploys: Set<Ploy>): List<Playbook> {
        val scores = playbooks.associateWith { it.signals.score(text, media, ploys) }
        return playbooks.sortedByDescending { if (it.id == generalId) CONFIDENT else scores.getValue(it) }
    }

    private fun Signals.score(text: String, media: Media, ploys: Set<Ploy>): Int =
        keywords.filter { it.text in text }.sumOf { it.weight } + (this.media[media] ?: 0) + ploys.sumOf { this.ploys[it] ?: 0 }

    /** 找出断掉的引用。加载时检查一次，剧本写错了当场就能发现。 */
    private fun brokenReferences(): List<String> =
        playbooks.flatMap { book ->
            val laws =
                book.nature.flatMap { it.laws } + book.roles.flatMap { it.laws } + book.elements.flatMap { it.laws } + book.positions.flatMap { it.laws } +
                    book.options.flatMap { it.laws } + book.timeLimits.flatMap { it.laws } + book.drafts.flatMap { it.laws }
            val elements = book.elements.map { it.id }.toSet()
            val told = book.roles.flatMap { it.verdicts }
            laws.filter { it !in articles }.map { "${book.id} 引用了不存在的条文 $it" } +
                book.cases.filter { it !in cases }.map { "${book.id} 引用了不存在的案例 $it" } +
                book.options.mapNotNull { it.channel }.filter { it !in channels }.map { "${book.id} 引用了不存在的渠道 $it" } +
                book.options.mapNotNull { it.draft }.filter { book.draft(it) == null }.map { "${book.id} 引用了不存在的文稿 $it" } +
                book.replies.mapNotNull { it.suggest }.filter { book.option(it) == null }.map { "${book.id} 建议了不存在的办法 $it" } +
                book.positions.flatMap { it.requires }.filter { it !in elements }.map { "${book.id} 的要求依赖不存在的要件 $it" } +
                book.timeLimits.map { it.from }.filter { book.fact(it)?.kind != FactKind.DATE }.map { "${book.id} 的期限从不存在的日期 $it 起算" } +
                Verdict.entries.filter { verdict -> told.count { it == verdict } != 1 }.map { "${book.id} 没有写清「${it.label}」起什么作用" }
        }

    companion object {
        /** 至少要有这么像，才排到「只想弄清真假」前面。 */
        private const val CONFIDENT = 3
        private val JSON = Json { ignoreUnknownKeys = true }

        /** [read] 按相对路径读出知识包里的一个文件。 */
        fun load(read: (String) -> String): KnowledgePack {
            val laws = JSON.decodeFromString<LawFile>(read("laws.json"))
            val channels = JSON.decodeFromString<ChannelFile>(read("channels.json"))
            val cases = JSON.decodeFromString<CaseFile>(read("cases.json"))
            val index = JSON.decodeFromString<PlaybookIndex>(read("playbooks/index.json"))
            val playbooks = index.playbooks.map { JSON.decodeFromString<Playbook>(read("playbooks/$it.json")) }
            val pack =
                KnowledgePack(
                    laws.version, LocalDate.parse(laws.checkedAt), laws.reviewAfterDays, laws.laws, laws.articles, channels.channels, cases.cases, playbooks, index.general,
                )
            val broken = pack.brokenReferences()
            require(broken.isEmpty()) { broken.joinToString("；") }
            return pack
        }
    }
}
