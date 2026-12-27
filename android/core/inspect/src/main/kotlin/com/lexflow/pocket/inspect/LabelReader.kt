package com.lexflow.pocket.inspect

import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.Box
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict

/** 画面上或正文里的一行字。[seconds] 是它在视频里的时间；[edge] 表示贴着画面的边或角。 */
data class SeenText(val text: String, val seconds: Double? = null, val edge: Boolean = false) {
    companion object {
        /** 标准要求提示放在画面的边或角，所以记下这行字离边有多近。 */
        fun of(text: String, box: Box, width: Int, height: Int, seconds: Double? = null): SeenText {
            val near = box.left < width * MARGIN || box.top < height * MARGIN || box.right > width * (1 - MARGIN) || box.bottom > height * (1 - MARGIN)
            return SeenText(text, seconds, near)
        }

        private const val MARGIN = 0.12
    }
}

/** 找到的提示语，和它支持的结论。 */
data class LabelReading(override val verdict: Verdict, override val cards: List<EvidenceCard>) : Reading

/**
 * 找画面上、正文里写明「AI 生成」的提示。
 *
 * 国家标准 GB 45438-2025 规定提示要同时有「AI」或「人工智能」，和「生成」或「合成」。
 * 光有这几个字还不够：新闻标题、评论里的猜测也会提到，所以只认整行就是提示的，
 * 并把原话摆出来，让用户自己看清是谁写的。
 */
object LabelReader {
    private const val LONGEST = 26

    /** 「人工智能生成内容」这样光秃秃的一句，不会比这更长。 */
    private const val SHORTEST_LABEL = 9
    private const val AI = """(?:A[Il1|]|人工智能|AIGC)"""
    private const val MADE = """(?:生成|合成|创作|制作|generated|made)"""
    private val LABEL = Regex("$AI.{0,8}$MADE|$MADE.{0,6}$AI|(?:made|created|generated)\\s*(?:with|by)\\s*AI", RegexOption.IGNORE_CASE)

    /** 猜测、提问、讨论和否认，都不是提示。 */
    private val TALK =
        Regex(
            """[?？]|吗|吧$|是不是|一看|感觉|觉得|估计|好像|应该|肯定|绝对|怎么|如何|教程|教你|警惕|谨防|小心|识别|检测|鉴别|辨别|治理|管理|办法|标准|新规|不是|并非|并不|非\s*AI|没有|未使用|无\s*AI|拒绝|禁止""",
            RegexOption.IGNORE_CASE,
        )
    private val UNSURE = Regex("""疑似|可能|或(?:为|由|含)""")

    /** 标准的提示常带半句「请仔细甄别」，不能因为这半句当成讨论。 */
    private val ADVICE = Regex("""请(?:您|大家)?(?:注意|仔细|谨慎|自行)?(?:甄别|鉴别|辨别|识别)""")

    /** 长段文字里，只有说自己的那一句才算，如「本文由 AI 生成」。 */
    private val SENTENCE = Regex("""[^。！？!?；;]+[！？!?]?""")
    private val SELF =
        Regex("""^\W*(?:(?:注|声明|提示|说明)\s*[:：]\s*)?(?:(?:本|以上|以下|该|此|全)\s*(?:篇|段|条)?\s*(?:文|内容|回答|回复|稿|作品|图|视频|音频|材料|报告)|内容(?:由|为))""")
    private val TOOL = Regex("""^\W*(?:即梦|可灵|豆包|海螺|通义万相|文心一格|清影|Vidu|Sora|Kling|Dreamina)\s*(?:$AI)?\W*$""", RegexOption.IGNORE_CASE)

    /** 读一段文字。整行就是提示的照样认，长行里再逐句找。 */
    fun read(words: String): LabelReading? =
        read(words.lines().flatMap { line -> if (line.trim().length <= LONGEST) listOf(line) else SENTENCE.findAll(line).map { it.value }.filter(SELF::containsMatchIn).toList() }.map { SeenText(it) })

    /**
     * 录音里念出来的提示，标准也认，如「本音频由人工智能生成」。
     *
     * 说话时随口也会提到 AI 生成，所以除了很短的一句，只认说的是这份内容自己。
     */
    fun heard(words: String): LabelReading? {
        val found = words.lines().filter { (it.length <= SHORTEST_LABEL || SELF.containsMatchIn(it)) && LABEL.containsMatchIn(it) && !TALK.containsMatchIn(it) && !UNSURE.containsMatchIn(it) }
        if (found.isEmpty()) return null
        val card =
            EvidenceCard(
                id = "spoken-label",
                basis = Basis.VISIBLE,
                observation = "录音里说「${found.first()}」。",
                support = "录音里说明了是 AI 生成。国家标准允许用语音做提示，这句的说法也符合。",
                limit = "这句话是手机听写的，请放一遍录音，核对原话和是谁说的。",
            )
        return LabelReading(Verdict.DECLARED, listOf(card))
    }

    fun read(lines: List<SeenText>): LabelReading? {
        val labels = lines.filter { it.text.trim().length <= LONGEST && LABEL.containsMatchIn(it.text) && !TALK.containsMatchIn(it.text.replace(ADVICE, "")) }
        val sure = labels.filter { !UNSURE.containsMatchIn(it.text) }
        val tools = lines.filter { it.edge && TOOL.matches(it.text) }
        return when {
            sure.isNotEmpty() -> LabelReading(Verdict.DECLARED, listOf(declared(sure)))
            labels.isNotEmpty() -> LabelReading(Verdict.CLUES, listOf(suspected(labels)))
            tools.isNotEmpty() -> LabelReading(Verdict.CLUES, listOf(watermark(tools)))
            else -> null
        }
    }

    private fun declared(found: List<SeenText>) =
        card(
            found,
            support = "发布的人、平台或工具写明了是 AI 生成。国家标准要求这样的提示要有「AI」或「人工智能」，加上「生成」或「合成」，它符合。",
            limit = "看清这行字是谁写的：平台或作者标的，和别人后来加上去的，分量不一样。它也不说明哪一部分是 AI 做的。",
        )

    private fun suspected(found: List<SeenText>) =
        card(
            found,
            support = "有人（多半是平台）认为它可能是 AI 生成的，可以作为进一步核实的理由。",
            limit = "写的是「可能」「疑似」，不是确认。平台自动识别也会认错。",
        )

    private fun watermark(found: List<SeenText>) =
        card(
            found,
            support = "画面边上有 AI 生成工具的名字，很像工具导出时自动加的水印。",
            limit = "介绍这个工具的内容里也会出现它的名字，水印也能后加。",
        )

    private fun card(found: List<SeenText>, support: String, limit: String): EvidenceCard {
        val first = found.first()
        val times = found.filter { it.text == first.text }.mapNotNull { it.seconds }.distinct()
        val place = if (times.isEmpty()) "" else "视频 ${times.joinToString("、") { moment(it) }} 的画面上"
        return EvidenceCard(
            id = "visible-label",
            basis = Basis.VISIBLE,
            observation = "${place}写着「${first.text.trim()}」。",
            support = support,
            limit = limit,
            details = found.map { it.text.trim() }.distinct().drop(1).map { "还写着「$it」" },
        )
    }

    private fun moment(seconds: Double): String = "%d:%02d".format(seconds.toInt() / 60, seconds.toInt() % 60)
}
