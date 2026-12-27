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
 * 光有这几个字还不够：招生广告、新闻标题、聊天里的一句话也会提到。整行就是一条提示的才算「写明」；
 * 有人说它是 AI 做的，只当线索；其余的不算。原话都摆出来，让用户自己看清是谁写的。
 */
object LabelReader {
    private const val LONGEST = 26

    /** 标点、空格和图标。不用 \W：电脑上它把汉字也算进去，手机上不算。 */
    private const val MARKS = """[^\p{L}\p{N}]*"""

    /** 「人工智能生成内容」这样光秃秃的一句，不会比这更长。 */
    private const val SHORTEST_LABEL = 9

    /** 识别常把 I 认成 l、1 或 |。前后不能连着别的字母，不然 Italy、handmade、Alice 里都有「AI」。 */
    private const val AI = """(?:(?<![A-Za-z])A[Il1|](?![A-Za-z])|人工智能|AIGC)"""

    /** 后面跟着这些字，说的是一样东西、一种人或一场活动，不是在说这份内容。 */
    private const val MADE = """(?:(?:生成|合成|创作|制作)(?!式|器|师|员|者|营|课|班|\s*(?:大赛|比赛|训练|工具箱|软件|平台|助手|神器|模型|指南|攻略|指令|提示词|公司|工作室|团队|接单)))"""
    private const val ENGLISH = """(?:$AI[\s-]?(?:generated|made|created)\b|\b(?:made|created|generated|produced)\s+(?:with|by|using)\s+$AI)"""
    private val LABEL = Regex("$AI.{0,8}$MADE|$MADE(?:自|于|工具|方式|来源)?\\s*[:：]?\\s*$AI|$ENGLISH", RegexOption.IGNORE_CASE)

    private const val TOOLS = "即梦|可灵|豆包|海螺|通义万相|通义|文心一格|文心一言|文心|清影|剪映|美图|混元|Vidu|Sora|Kling|Dreamina"
    private const val WORKS = "作品|内容|图片|图像|照片|视频|短片|音频|声音|配音|歌曲|音乐|文章|文字|文本|回答|回复|笔记|材料|报告|画面|人物|形象|角色|素材|场景|封面|海报|插图|配图|人像|图|文|稿|片"

    /** 整行就是一条提示：谁或什么 + 由 + AI + 生成 + 的什么，后面只能是标点、空格或「仅供参考」这样的半句。 */
    private val WHOLE =
        Regex(
            "^(?:.{0,24}?$ENGLISH|$MARKS(?:.{0,12}[\\s:：|·丨@（(【\\[「])?" +
                "(?:(?:本|以上|以下|该|此|全|部分|文中|片中|图中)?\\s*(?:篇|段|条)?\\s*(?:$WORKS))?\\s*" +
                "(?:(?:均|都|全部|皆|是|为|系|由|含有?|包含|使用了?|采用了?|运用了?|借助|通过|经|基于|来自|用)\\s*){0,3}(?:$TOOLS)?\\s*" +
                "$AI(?:技术|工具|大?模型|算法|辅助|自动|智能|数字人|虚拟人|换脸|拟声|绘画|语音|$WORKS|进行|所|[\\s·、/-])*(?:$MADE[\\s、/或和及]*)+" +
                "(?:的)?(?:技术)?(?:$MADE)?(?:$WORKS)?(?:的)?(?=$|[^\\p{L}\\p{N}]|仅供|请|不代表|切?勿))",
            RegexOption.IGNORE_CASE,
        )

    /** 一句话说到「是 AI 做的」就收住了，像在说这份内容，但不是提示的写法，如聊天里的「这张图是 AI 生成的」。 */
    private val ENDS = Regex("$AI.{0,8}$MADE(?:$WORKS)?的?(?:$WORKS)?$MARKS$", RegexOption.IGNORE_CASE)

    /** 光写着「AI 创作」「AI 制作」的，多半是应用里的按钮。标准用的词是「生成」和「合成」。 */
    private val BUTTON = Regex("^$MARKS$AI\\s*(?:创作|制作)$MARKS$", RegexOption.IGNORE_CASE)

    /** 猜测、提问、讨论和否认，都不是提示。 */
    private val TALK =
        Regex(
            """[?？]|吗|吧$|是不是|一看|感觉|觉得|估计|好像|应该|肯定|绝对|怎么|如何|教程|教你|教大家|教学|教会|学会|带你|警惕|谨防|小心|识别|检测|鉴别|辨别|治理|管理|办法|标准|新规|不是|并非|并不|非\s*AI|没有|未使用|无\s*AI|拒绝|禁止|\bnot?\b|n't|""" +
                """大赛|比赛|报名|招募|招生|招聘|课程|学习|入门|接单|变现|赚钱|副业|揭秘|曝光|辟谣|造谣|举报|投诉|整治|打击|听说|据说|有人|网友|[他她]们?说|""" +
                // 「不要用 AI 生成的图」是在提要求；「AI 生成，请勿模仿」里的「请勿」在后面，还是提示。
                """(?:别|不要|勿|不得|严禁|不许|不准|谢绝|抵制|反对).{0,8}$AI""",
            RegexOption.IGNORE_CASE,
        )
    private val UNSURE = Regex("""疑似|可能|或(?:为|由|含)""")

    /** 标准的提示常带半句「请仔细甄别」，不能因为这半句当成讨论。 */
    private val ADVICE = Regex("""请(?:您|大家)?(?:注意|仔细|谨慎|自行)?(?:甄别|鉴别|辨别|识别)""")

    /** 长段文字里，只有说自己的那一句才算，如「本文由 AI 生成」。 */
    private val SENTENCE = Regex("""[^。！？!?；;]+[！？!?]?""")
    private val SELF =
        Regex("""^$MARKS(?:(?:注|声明|提示|说明)\s*[:：]\s*)?(?:(?:本|以上|以下|该|此|全)\s*(?:篇|段|条)?\s*(?:文|内容|回答|回复|稿|作品|图|视频|音频|材料|报告)|内容(?:由|为))""")

    /** 剪辑软件的名字不算：普通视频导出时也带。 */
    private val TOOL = Regex("""^$MARKS(?:即梦|可灵|豆包|海螺|通义万相|文心一格|清影|Vidu|Sora|Kling|Dreamina)\s*(?:$AI)?$MARKS$""", RegexOption.IGNORE_CASE)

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
        val labels = lines.filter { it.text.trim().length <= LONGEST && LABEL.containsMatchIn(it.text) && !BUTTON.matches(it.text) && !TALK.containsMatchIn(it.text.replace(ADVICE, "")) }
        val (unsure, plain) = labels.partition { UNSURE.containsMatchIn(it.text) }
        val sure = plain.filter { WHOLE.containsMatchIn(it.text) || SELF.containsMatchIn(it.text) }
        val told = plain.filter { ENDS.containsMatchIn(it.text) }
        val tools = lines.filter { it.edge && TOOL.matches(it.text) }
        return when {
            sure.isNotEmpty() -> LabelReading(Verdict.DECLARED, listOf(declared(sure)))
            unsure.isNotEmpty() -> LabelReading(Verdict.CLUES, listOf(suspected(unsure)))
            told.isNotEmpty() -> LabelReading(Verdict.CLUES, listOf(mentioned(told)))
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

    private fun mentioned(found: List<SeenText>) =
        card(
            found,
            support = "有人说到它是 AI 生成的，可以作为进一步核实的理由。",
            limit = "这不是平台或作者标的那种提示，可能是聊天、评论里的一句话，也可能说的是别的内容。",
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
