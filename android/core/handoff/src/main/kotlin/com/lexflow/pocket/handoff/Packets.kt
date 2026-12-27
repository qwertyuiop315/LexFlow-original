package com.lexflow.pocket.handoff

import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.model.Day
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * 手机交给电脑的材料。
 *
 * 全部是脱敏后的内容：称呼、号码、地址都换成了占位符，对照表留在手机上。
 * 帮手看得懂事情经过，但看不到具体是谁。
 */
@Serializable
data class CasePacket(
    @SerialName("schema_version") val schemaVersion: Int = 1,
    val title: String,
    val playbook: String,
    @SerialName("playbook_title") val playbookTitle: String,
    val summary: String,
    val amount: String? = null,
    @SerialName("due_date") val dueDate: Day? = null,
    val timeline: List<TimelineEntry>,
    val elements: List<ElementEntry>,
    val evidence: List<EvidenceEntry>,
    val drafts: List<DraftEntry>,
    val questions: List<String> = emptyList(),
    /** 请帮手看什么。 */
    val ask: String,
) {
    /** 同一份内容的可读版本，确认页上给用户看，每个字段都会出现。 */
    fun readable(): String =
        listOfNotNull(
            "$playbookTitle · $title",
            summary,
            amount?.let { "还差：$it" },
            dueDate?.let { "约定的日子：${readable(it)}" },
            "想请你看：$ask",
            section("经过", timeline.map { "${readable(it.day)} ${it.who}：${it.text}" }),
            section("要说明的事实", elements.map(ElementEntry::readable)),
            section("材料清单", evidence.map { "${it.title}（${it.kind}${it.sha256?.let { digest -> "，指纹 ${digest.take(12)}" }.orEmpty()}）${it.text?.let { text -> "\n$text" }.orEmpty()}" }),
            section("稿子", drafts.map { "《${it.title}》\n${it.text}" }),
            section("还没确认的事", questions),
        ).joinToString("\n\n")

    private fun section(title: String, lines: List<String>): String? = lines.takeIf { it.isNotEmpty() }?.joinToString("\n", prefix = "【$title】\n")
}

@Serializable
data class TimelineEntry(val day: Day, val who: String, val text: String)

@Serializable
data class ElementEntry(val title: String, val proven: Boolean, val materials: List<String>, val missing: List<String>) {
    fun readable(): String {
        val have = materials.takeIf { it.isNotEmpty() }?.let { "已有 ${it.joinToString("、")}" }
        val more = missing.takeIf { !proven && it.isNotEmpty() }?.let { "能补的有 ${it.joinToString("、")}" }
        return listOfNotNull("$title：${if (proven) "材料够了" else "材料还不够"}", have, more).joinToString("，")
    }
}

@Serializable
data class EvidenceEntry(val id: String, val title: String, val kind: String, val sha256: String? = null, val text: String? = null)

@Serializable
data class DraftEntry(val id: String, val title: String, val text: String, val laws: List<String> = emptyList())

/** 帮手的意见。文稿修改带着占位符回来，到手机上再换回真名。 */
@Serializable
data class AdvicePacket(
    @SerialName("schema_version") val schemaVersion: Int = 1,
    val comment: String,
    val laws: List<String> = emptyList(),
    @SerialName("draft_edits") val draftEdits: List<DraftEdit> = emptyList(),
    @SerialName("evidence_requests") val evidenceRequests: List<String> = emptyList(),
)

@Serializable
data class DraftEdit(val id: String, val text: String, val reason: String)

object Packets {
    private val JSON = Json { ignoreUnknownKeys = true }

    fun encode(packet: CasePacket): ByteArray = JSON.encodeToString(CasePacket.serializer(), packet).toByteArray()

    fun decodeAdvice(bytes: ByteArray): AdvicePacket = JSON.decodeFromString(AdvicePacket.serializer(), bytes.decodeToString())
}
