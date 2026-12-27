package com.lexflow.pocket.handoff

import com.lexflow.pocket.matter.Review
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.PloySign
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * 手机交给电脑的材料。
 *
 * 文字全部脱敏：称呼、号码、地址都换成了占位符，对照表留在手机上。
 * 原文件默认不带；用户勾选了的，另外加密上传，这里只记名字、大小和指纹。
 */
@Serializable
data class CasePacket(
    @SerialName("schema_version") val schemaVersion: Int,
    val title: String,
    /** 还没说是哪类处境、只想请人看看真假时为空。 */
    val playbook: String? = null,
    @SerialName("playbook_title") val playbookTitle: String,
    /** 这件事的来龙去脉，每行一个已经填了的事实。 */
    val facts: List<FactEntry> = emptyList(),
    val materials: List<MaterialEntry>,
    val timeline: List<TimelineEntry> = emptyList(),
    val elements: List<ElementEntry> = emptyList(),
    val drafts: List<DraftEntry> = emptyList(),
    val questions: List<String> = emptyList(),
    /** 请工作台看什么。 */
    val ask: String,
) {
    /** 同一份内容的可读版本，确认页上给用户看，每个字段都会出现。 */
    fun readable(): String =
        listOfNotNull(
            "$playbookTitle · $title",
            "想请你看：$ask",
            section("情况", facts.map { "${it.label}：${it.value}" }),
            section("材料和鉴别结果", materials.map(MaterialEntry::readable)),
            section("经过", timeline.map { "${readable(it.day)} ${it.who}：${it.text}" }),
            section("要说明的事实", elements.map(ElementEntry::readable)),
            section("稿子", drafts.map { "《${it.title}》\n${it.text}" }),
            section("还没确认的事", questions),
        ).joinToString("\n\n")

    private fun section(title: String, lines: List<String>): String? = lines.takeIf { it.isNotEmpty() }?.joinToString("\n", prefix = "【$title】\n")

    companion object {
        const val VERSION = 2
    }
}

@Serializable
data class FactEntry(val label: String, val value: String)

/** 一份材料，连同手机上的鉴别结果。工作台照 [sha256] 确认复核的是不是同一个文件。 */
@Serializable
data class MaterialEntry(
    val id: String,
    val title: String,
    val media: Media? = null,
    val arrival: Arrival,
    val sha256: String? = null,
    val text: String? = null,
    val inspection: Inspection? = null,
    /** 有值说明原文件也加密交过去了。 */
    val attachment: Attachment? = null,
) {
    fun readable(): String {
        val result = inspection?.let { "\n手机初查：${it.verdict.label}" + (it.cards.flatMap(::shown) + it.signs.map(::shown)).joinToString("") }
        val original = attachment?.let { "\n连同原文件（${media?.label ?: it.type}，${it.bytes / 1024} KB）一起加密交过去" }
        return "$title（${arrival.label}${sha256?.let { "，指纹 ${it.take(12)}" }.orEmpty()}）${result.orEmpty()}${original.orEmpty()}${text?.let { "\n$it" }.orEmpty()}"
    }
}

private fun shown(card: EvidenceCard): List<String> = listOf("\n· ${card.observation}") + card.details.map { "\n　$it" }

private fun shown(sign: PloySign): String = "\n· 对得上的话术：${sign.ploy.label}" + sign.quote.takeIf { it.isNotEmpty() }?.let { "，「$it」" }.orEmpty()

@Serializable
data class Attachment(val type: String, val bytes: Long)

@Serializable
data class TimelineEntry(val day: Day, val who: String, val text: String)

@Serializable
data class ElementEntry(val title: String, val proven: Boolean, val materials: List<String>, val missing: List<String>) {
    fun readable(): String {
        val have = materials.takeIf { it.isNotEmpty() }?.let { "已有：${it.joinToString("、")}" }
        val more = missing.takeIf { !proven && it.isNotEmpty() }?.let { "还可以补：${it.joinToString("、")}" }
        return listOfNotNull("$title：${if (proven) "材料够了" else "材料还不够"}", have, more).joinToString("；")
    }
}

@Serializable
data class DraftEntry(val id: String, val title: String, val text: String, val laws: List<String> = emptyList())

/** 工作台的意见和复核结果。文稿修改带着占位符回来，到手机上再换回真名。 */
@Serializable
data class AdvicePacket(
    @SerialName("schema_version") val schemaVersion: Int = CasePacket.VERSION,
    val comment: String,
    val laws: List<String> = emptyList(),
    /** 工作台对原文件的复核，每份材料一条。 */
    val reviews: List<Review> = emptyList(),
    @SerialName("draft_edits") val draftEdits: List<DraftEdit> = emptyList(),
    @SerialName("evidence_requests") val evidenceRequests: List<String> = emptyList(),
)

@Serializable
data class DraftEdit(val id: String, val text: String, val reason: String)

object Packets {
    private val JSON = Json { ignoreUnknownKeys = true }

    fun encode(packet: CasePacket): ByteArray = JSON.encodeToString(CasePacket.serializer(), packet).toByteArray()

    /** 能解开说明确实是那台电脑发的；内容还读不通，就是两边的版本对不上，同样不打开。 */
    fun decodeAdvice(bytes: ByteArray): AdvicePacket =
        try {
            JSON.decodeFromString(AdvicePacket.serializer(), bytes.decodeToString())
        } catch (_: IllegalArgumentException) {
            throw TamperedException()
        }
}
