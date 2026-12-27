package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.file.c2pa.Credential
import com.lexflow.pocket.model.Verdict

/** 读到的东西归好类，并定出文件标识这一项单独支持的结论。 */
internal class Findings(contents: Contents, val credential: Credential?) {
    val labels: List<AigcLabel> = AigcLabel.find(contents.fields)

    /** IPTC 的来源类型。2025.1 版新加的两个字段专门写用了什么 AI、提示词是什么，写了就等于写明用了 AI。 */
    val sources: List<Field> = contents.fields.filter { it.name in SOURCE_FIELDS || it.name in AI_FIELDS }.distinctBy { it.name to it.value }
    val traces = Traces(contents.fields + credential?.agents.orEmpty())

    /** 凭证也可以不放在文件里，只写一个网址。这里不联网，只告诉用户有这回事。 */
    val remote: String? = contents.fields.firstOrNull { it.name == "dcterms:provenance" }?.value
    val damaged: Boolean = contents.damaged

    val sourceSaysAi: Boolean = sources.any { it.name in AI_FIELDS || SourceType.of(it.value)?.ai == true }

    /**
     * 能不能算「写明」，看写的人是不是在按公开的规定说明来源：国家标准的「属于」、IPTC 的 AI 取值、
     * 核对得上的内容凭证都是。标准里的「可能」「疑似」本来就不是写明；工具留下的记录没有这层意思，
     * 所以都只算线索。凭证签过名的说明没动过、只是文件内容变了，也算线索：多半是 AI 图后来改过，
     * 但也可能是从别的文件搬来的。
     */
    val verdict: Verdict? =
        when {
            credential?.verified == true && credential.sources.any { it.ai } -> Verdict.DECLARED
            labels.any { it.level == AigcLabel.Level.IS } || sourceSaysAi -> Verdict.DECLARED
            credential?.captured == true -> Verdict.CAPTURED
            labels.isNotEmpty() || traces.generators.isNotEmpty() -> Verdict.CLUES
            credential?.active?.refuted == false && credential.sources.any { it.ai } -> Verdict.CLUES
            else -> null
        }

    private companion object {
        val SOURCE_FIELDS = setOf("Iptc4xmpExt:DigitalSourceType", "Iptc4xmpExt:DigitalSourceFileType", "Iptc4xmpExt:DigitalSourcefileType")
        val AI_FIELDS = setOf("Iptc4xmpExt:AISystemUsed", "Iptc4xmpExt:AIPromptInformation")
    }
}
