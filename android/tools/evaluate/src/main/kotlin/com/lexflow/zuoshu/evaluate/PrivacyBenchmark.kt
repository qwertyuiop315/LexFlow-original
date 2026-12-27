package com.lexflow.zuoshu.evaluate

import com.lexflow.zuoshu.chat.ChatLayoutReader
import com.lexflow.zuoshu.image.RgbImage
import com.lexflow.zuoshu.language.TextSimilarity
import com.lexflow.zuoshu.ocr.TextLine
import com.lexflow.zuoshu.ocr.TextReader
import com.lexflow.zuoshu.privacy.ScreenshotMask
import com.lexflow.zuoshu.privacy.SensitiveScanner
import java.io.File
import java.time.LocalDateTime
import kotlinx.serialization.Serializable

/** 混在消息里、不该给别人看的一处内容。 */
@Serializable
data class Secret(val kind: String, val value: String)

/** 一类内容的计数：处理以后仍然读得出来的有几处。 */
@Serializable
data class SecretScore(val total: Int = 0, val leftInText: Int = 0, val leftInPicture: Int = 0) {
    operator fun plus(o: SecretScore) = SecretScore(total + o.total, leftInText + o.leftInText, leftInPicture + o.leftInPicture)

    fun summary() = "$total 处  换成代号的文字里仍读得出 ${share(leftInText)}  打码的截图上仍读得出 ${share(leftInPicture)}"

    private fun share(left: Int) = "$left 处（%.1f%%）".format(100.0 * left / maxOf(1, total))
}

/** 不含敏感内容的消息，有没有被误遮。 */
@Serializable
data class HarmScore(val messages: Int = 0, val touchedInText: Int = 0, val unreadable: Int = 0) {
    operator fun plus(o: HarmScore) = HarmScore(messages + o.messages, touchedInText + o.touchedInText, unreadable + o.unreadable)

    fun summary() = "$messages 条普通消息  文字里误遮 $touchedInText 条  截图打码后读不出 $unreadable 条"
}

/**
 * 测脱敏：该遮的遮全了没有，不该遮的有没有遮掉。
 *
 * 两半都是端到端的。文字：从截图里认出对话，换成代号，看还剩什么。
 * 截图：认字、找位置、涂掉，再把涂过的图从头认一遍，看还读不读得出来。
 */
class PrivacyBenchmark(private val reader: TextReader, private val verbose: Boolean) {
    private val layout = ChatLayoutReader()

    fun run(directory: File): Pair<Map<String, SecretScore>, HarmScore> {
        val scores = sortedMapOf<String, SecretScore>()
        var harm = HarmScore()
        ScreenTruth.all(directory).forEach { truth ->
            val names = (listOfNotNull(truth.title) + truth.items.mapNotNull { it.name }).distinct()
            val image = loadImage(directory.resolve(truth.image))
            val lines = reader.read(image)
            val masked = ScreenshotMask.apply(image, lines, names)
            val left = reader.read(masked)
            val messages = truth.items.filter { it.type == "message" && it.complete }
            val ordinary = truth.items.filter { it.secrets.isEmpty() }.map { it.text }
            val all = truth.items.flatMap { it.secrets }.map { it.value }.distinct()
            val inText = plain(said(image, lines).map { hidden(it, names) })
            val inPicture = plain(left.map { it.text })
            messages.forEach { message ->
                message.secrets.forEach { secret ->
                    // 同一张图上的卡号常有一样的开头，只看这一处独有的部分，才不会一处漏了算成好几处。
                    val elsewhere = plain(ordinary + (all - secret.value))
                    val byText = readable(secret.value, inText, elsewhere)
                    val byPicture = readable(secret.value, inPicture, elsewhere)
                    if (verbose && (byText || byPicture)) println("  ${truth.image} ${secret.kind}：${message.text}${if (byText) "  文字里还有" else ""}${if (byPicture) "  图上还有" else ""}")
                    val score = SecretScore(1, if (byText) 1 else 0, if (byPicture) 1 else 0)
                    scores.merge(secret.kind, score, SecretScore::plus)
                    scores.merge(ALL, score, SecretScore::plus)
                }
            }
            val again = said(masked, left)
            messages.filter { it.secrets.isEmpty() }.forEach { message ->
                val touched = SensitiveScanner.scan(message.text, names).isNotEmpty()
                val lost = again.none { TextSimilarity.similarity(it, message.text) >= STILL_READABLE }
                if (verbose && (touched || lost)) println("  ${truth.image} 误遮：${message.text}")
                harm += HarmScore(1, if (touched) 1 else 0, if (lost) 1 else 0)
            }
        }
        return scores to harm
    }

    private fun said(image: RgbImage, lines: List<TextLine>): List<String> = layout.read(image, lines, LocalDateTime.now()).messages.map { it.text }

    private fun hidden(text: String, names: List<String>): String =
        SensitiveScanner.scan(text, names).sortedByDescending { it.span.start }.fold(text) { rest, found -> rest.replaceRange(found.span.start, found.span.end, "｜") }

    /** 连着露出四个字就算没遮住：手机号露四位往往就能对上人，地址露四个字就能找到路名。别的消息里碰巧也有的不算。 */
    private fun readable(secret: String, seen: String, elsewhere: String): Boolean =
        plain(secret).windowed(EXPOSED).any { it in seen && it !in elsewhere }

    private fun plain(text: String) = text.filter { it.isLetterOrDigit() }.lowercase()

    /** 每行单独看。不相干的两行首尾相接，会凑出本来没有的号码。 */
    private fun plain(texts: List<String>) = texts.joinToString("\n", transform = ::plain)

    private companion object {
        const val ALL = "全部"
        const val EXPOSED = 4
        const val STILL_READABLE = 0.85f
    }
}
