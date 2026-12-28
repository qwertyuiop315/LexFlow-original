package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard

/** 把文件里读到的东西写成证据卡。每张只说一件事：看到了什么、能支持什么、不能判断什么。 */
internal class FileCards(private val found: Findings, private val format: FileFormat?, private val original: Boolean) {
    fun all(): List<EvidenceCard> =
        listOfNotNull(found.credential?.let { CredentialCard(it).card() }) + found.labels.mapIndexed(::label) + listOfNotNull(source(), generator(), camera(), software(), nothing())

    private fun label(index: Int, label: AigcLabel): EvidenceCard {
        val wording = label.level?.let { "写着${it.wording}人工智能生成合成内容" } ?: "但是性质一项写的是「${label.written ?: "空"}」，标准里没有这个值"
        return EvidenceCard(
            id = if (index == 0) "aigc-label" else "aigc-label-${index + 1}",
            basis = Basis.MARK,
            observation = "文件里有国家标准规定的 AI 标识，$wording。",
            support =
                when (label.level) {
                    AigcLabel.Level.IS -> "提供 AI 生成服务的一方，按规定要在文件里写上这个标识。写「属于」，就是写明了内容是 AI 生成或合成的。"
                    AigcLabel.Level.MAYBE -> "按《人工智能生成合成内容标识办法》第六条，发布的人声明过是 AI 生成的，平台就写「可能」。"
                    AigcLabel.Level.SUSPECTED -> "按《人工智能生成合成内容标识办法》第六条，平台检测到了 AI 生成的痕迹，就写「疑似」。"
                    null -> "这个字段是专门给 AI 生成合成的内容用的，可以作为进一步核实的理由。"
                },
            limit = "这段文字没有签名保护，能改、能删，也能抄到别的文件里。它也不说明哪一部分是 AI 做的。",
            details =
                listOf("写在：${label.place}") +
                    label.entries.map { (key, value) -> line(title(key), if (key == "Label") "$value${label.level?.let { "（${it.wording}）" }.orEmpty()}" else value) } +
                    listOfNotNull(label.producer, label.propagator).distinct().mapNotNull(::company),
        )
    }

    /** 前面写中文，后面留着标准里的字段名，方便对照原文件。 */
    private fun title(key: String): String = LABEL_FIELDS[key]?.let { "$it $key" } ?: key

    /** 编码第 5 到 22 位是统一社会信用代码（TC260-PG-20252A）。用户可以自己去查，不替他断定是哪家。 */
    private fun company(code: String): String? =
        COMPANY.matchEntire(code)?.let { "${it.groupValues[1]} 是统一社会信用代码，可以到国家企业信用信息公示系统查是哪家单位" }

    private fun source(): EvidenceCard? {
        if (found.sources.isEmpty()) return null
        val meanings = found.sources.mapNotNull { SourceType.of(it.value)?.meaning }.distinct()
        return EvidenceCard(
            id = "source-type",
            basis = Basis.MARK,
            observation =
                when {
                    meanings.isNotEmpty() -> "文件里的来源类型写着：${meanings.joinToString("；")}。"
                    found.sourceSaysAi -> "文件里写着用了哪种 AI 或什么提示词。"
                    else -> "文件里有来源类型，写的不是通用词表里的值。"
                },
            support =
                if (found.sourceSaysAi) "这是国际新闻电信理事会（IPTC）定的通用字段，不少 AI 工具用它写明来源。" else "这是国际新闻电信理事会（IPTC）定的通用字段，写的内容没有指向 AI。",
            limit = "这个字段没有签名保护，能改、能删，写的对不对要看是谁写的。",
            details = found.sources.map(::line),
        )
    }

    private fun generator(): EvidenceCard? {
        val traces = found.traces.generators.ifEmpty { return null }
        val tools = traces.map { it.tool }.distinct().joinToString("、")
        return EvidenceCard(
            id = "generator-trace",
            basis = Basis.TRACE,
            observation = "文件里留着 $tools 的记录。",
            support = "$tools 是 AI 生成工具，导出文件时会自动写进这样的内容。",
            limit = "这不是正式的标识，能改、能抄。有的工具也能只做放大、裁剪这类处理，说明不了内容全是 AI 生成的。",
            details = traces.map { line(it.field) },
        )
    }

    private fun camera(): EvidenceCard? {
        val fields = found.traces.camera.ifEmpty { return null }
        val device = fields.filter { it.name.endsWith("ake") || it.name.endsWith("odel") || it.name.endsWith("anufacturer") }.map { it.value }.distinct().joinToString(" ")
        val located = fields.any { it.name == Contents.LOCATION }
        return EvidenceCard(
            id = "camera-trace",
            basis = Basis.TRACE,
            observation = "文件里有拍摄记录，设备写的是 $device。",
            support = "和手机、相机直接拍出来的文件相符。",
            limit = "拍摄记录没有签名保护，用软件就能改，不能单凭它说是拍出来的。",
            details =
                fields.filter { it.name != Contents.LOCATION }.map(::line) +
                    if (located) listOf("文件里还带着拍摄地点，这里不显示。把原文件发给别人，地点也会一起发出去") else emptyList(),
        )
    }

    private fun software(): EvidenceCard? {
        val fields = found.traces.software.ifEmpty { return null }
        return EvidenceCard(
            id = "software-trace",
            basis = Basis.TRACE,
            observation = "文件里写着处理过它的软件：${fields.map { clip(it.value, 40) }.distinct().take(3).joinToString("、")}。",
            support = "说明文件经过这些软件保存、导出或转码。",
            limit = "修图、剪辑和转码软件都会留下名字，不等于用 AI 生成过。",
            details = fields.map(::line),
        )
    }

    /** 原文件里什么都没找到时说明白：没有标识证明不了是真的。不是原文件时，由汇总的一方统一提醒。 */
    private fun nothing(): EvidenceCard? {
        if (!original || found.credential != null || found.labels.isNotEmpty() || found.sources.isNotEmpty() || found.traces.generators.isNotEmpty()) return null
        return EvidenceCard(
            id = "no-mark",
            basis = Basis.QUALITY,
            observation = if (format == null) "认不出这个文件的格式，读不了里面的标识。" else "文件里没有找到 AI 标识，也没有内容凭证。",
            support = "只能说明这个文件没有写明来源。",
            limit = "没有标识不等于是真的。聊天软件压缩、平台转码、截图再保存都会丢掉标识，也有人专门去掉，有的工具本来就不写。",
            details =
                listOfNotNull(
                    "文件有的地方读不通，那里有没有标识不知道".takeIf { found.damaged },
                    found.remote?.let { "文件写着凭证放在网上，这里没有联网去取：${clip(it)}" },
                ),
        )
    }

    companion object {
        private val COMPANY = Regex("0011([0-9A-Z]{18})[0-9A-Z]{5}")

        private val LABEL_FIELDS =
            mapOf(
                "Label" to "标签",
                "ContentProducer" to "生成方",
                "ProduceID" to "制作编号",
                "ContentPropagator" to "传播方",
                "Propagator" to "传播方",
                "PropagateID" to "传播编号",
                "ReservedCode1" to "预留字段",
                "ReservedCode2" to "预留字段",
            )

        fun line(field: Field): String = "${field.place} ${line(field.name, field.value)}"

        fun line(name: String, value: String): String = "$name：${clip(value)}"

        /** 原文照抄，太长就只留开头，并写明一共多长。 */
        fun clip(text: String, longest: Int = 200): String {
            val flat = text.replace(Regex("\\s+"), " ")
            return if (flat.length <= longest) flat else "${flat.take(longest)}…（共 ${flat.length} 个字符，只显示开头）"
        }
    }
}
