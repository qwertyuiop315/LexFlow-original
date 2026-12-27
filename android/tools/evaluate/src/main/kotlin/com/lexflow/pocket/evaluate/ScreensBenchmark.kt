package com.lexflow.pocket.evaluate

import com.lexflow.pocket.chat.ChatLayoutReader
import com.lexflow.pocket.language.TextSimilarity
import com.lexflow.pocket.model.ChatMessage
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.ocr.TextReader
import java.io.File
import java.time.LocalDateTime
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
data class ScreenTruth(
    val image: String,
    val skin: String,
    val group: Boolean,
    val long: Boolean,
    val title: String? = null,
    val jpeg: Int? = null,
    val items: List<TruthItem>,
) {
    companion object {
        private val JSON = Json { ignoreUnknownKeys = true }

        fun all(directory: File): List<ScreenTruth> =
            directory.listFiles { file -> file.extension == "json" }.orEmpty().sorted()
                .also { require(it.isNotEmpty()) { "$directory 里没有截图标准答案" } }
                .map { JSON.decodeFromString(it.readText()) }
    }
}

@Serializable
data class TruthItem(
    val type: String,
    val text: String,
    val speaker: String? = null,
    val name: String? = null,
    val kind: String? = null,
    val box: List<Int> = emptyList(),
    /** 滚动时被切掉一部分的消息不计分。 */
    val complete: Boolean = true,
    /** 混在这条消息里、该遮住的内容。 */
    val secrets: List<Secret> = emptyList(),
)

/** 可以相加的计数，最后再换算成比例。 */
@Serializable
data class ScreenScore(
    val screens: Int = 0,
    val expected: Int = 0,
    val matched: Int = 0,
    val extra: Int = 0,
    val rightSpeaker: Int = 0,
    val exactText: Int = 0,
    val characters: Int = 0,
    val characterErrors: Int = 0,
    val titles: Int = 0,
    val rightTitles: Int = 0,
    val names: Int = 0,
    val rightNames: Int = 0,
    val milliseconds: Double = 0.0,
) {
    operator fun plus(o: ScreenScore) =
        ScreenScore(
            screens + o.screens, expected + o.expected, matched + o.matched, extra + o.extra, rightSpeaker + o.rightSpeaker,
            exactText + o.exactText, characters + o.characters, characterErrors + o.characterErrors, titles + o.titles,
            rightTitles + o.rightTitles, names + o.names, rightNames + o.rightNames, milliseconds + o.milliseconds,
        )

    fun summary(): String {
        fun share(a: Int, b: Int) = if (b == 0) "  —  " else "%5.1f%%".format(100.0 * a / b)
        return "$screens 张  消息找全 ${share(matched, expected)}  多出 $extra 条  说话人 ${share(rightSpeaker, matched)}  " +
            "整条无误 ${share(exactText, expected)}  字符错误率 ${"%.2f%%".format(100.0 * characterErrors / maxOf(1, characters))}  " +
            "标题 ${share(rightTitles, titles)}  群昵称 ${share(rightNames, names)}  平均 ${"%.0f".format(milliseconds / maxOf(1, screens))} 毫秒"
    }
}

/** 用合成截图检验「字认得对不对、消息分得对不对、是谁说的」。 */
class ScreensBenchmark(private val reader: TextReader, private val verbose: Boolean) {
    private val layout = ChatLayoutReader()

    fun run(directory: File): Map<String, ScreenScore> {
        val scores = sortedMapOf<String, ScreenScore>()
        ScreenTruth.all(directory).forEach { truth ->
            val score = score(truth, directory)
            val labels = listOfNotNull("全部", "样式 ${truth.skin}", "长截图".takeIf { truth.long }, "群聊".takeIf { truth.group }, "有压缩".takeIf { truth.jpeg != null })
            labels.forEach { scores.merge(it, score, ScreenScore::plus) }
            if (verbose) println("${truth.image} ${truth.skin}: ${score.summary()}")
        }
        return scores
    }

    private fun score(truth: ScreenTruth, directory: File): ScreenScore {
        val image = loadImage(directory.resolve(truth.image))
        val started = System.nanoTime()
        val transcript = layout.read(image, reader.read(image), LocalDateTime.of(2026, 12, 27, 9, 0))
        val elapsed = (System.nanoTime() - started) / 1e6
        val expected = truth.items.filter { it.type == "message" }
        val actual = transcript.messages.filter { it.speaker != Speaker.SYSTEM }
        val pairs = align(expected, actual)
        val counted = pairs.filter { it.first?.complete == true }
        val matched = counted.filter { it.second != null }
        if (verbose) report(truth, pairs, transcript.title)
        return ScreenScore(
            screens = 1,
            expected = counted.size,
            matched = matched.size,
            extra = pairs.count { (want, got) -> want == null && !partOfCutMessage(got!!.text, expected) },
            rightSpeaker = matched.count { (want, got) -> want!!.speaker == got!!.speaker.name.lowercase() },
            exactText = matched.count { (want, got) -> clean(want!!.text) == clean(got!!.text) },
            characters = counted.sumOf { clean(it.first!!.text).length },
            characterErrors = counted.sumOf { (want, got) -> TextSimilarity.editDistance(clean(want!!.text), clean(got?.text.orEmpty())) },
            titles = if (truth.title == null) 0 else 1,
            rightTitles = if (truth.title != null && truth.title == transcript.title) 1 else 0,
            names = matched.count { it.first!!.name != null },
            rightNames = matched.count { (want, got) -> want!!.name != null && want.name == got!!.name },
            milliseconds = elapsed,
        )
    }

    /** 只露出半截的消息，读到多少都不算多出。 */
    private fun partOfCutMessage(text: String, expected: List<TruthItem>): Boolean =
        expected.any { !it.complete && TextSimilarity.normalized(text) in TextSimilarity.normalized(it.text) }

    /** 按先后顺序配对：允许漏掉或多出，但不允许打乱次序。 */
    private fun align(expected: List<TruthItem>, actual: List<ChatMessage>): List<Pair<TruthItem?, ChatMessage?>> {
        val gain = Array(expected.size + 1) { FloatArray(actual.size + 1) }
        for (i in expected.indices.reversed()) {
            for (j in actual.indices.reversed()) {
                val similar = TextSimilarity.similarity(expected[i].text, actual[j].text)
                val pair = if (similar >= MATCH) similar + gain[i + 1][j + 1] else 0f
                gain[i][j] = maxOf(pair, gain[i + 1][j], gain[i][j + 1])
            }
        }
        val pairs = mutableListOf<Pair<TruthItem?, ChatMessage?>>()
        var i = 0
        var j = 0
        while (i < expected.size || j < actual.size) {
            val similar = if (i < expected.size && j < actual.size) TextSimilarity.similarity(expected[i].text, actual[j].text) else 0f
            when {
                similar >= MATCH && gain[i][j] == similar + gain[i + 1][j + 1] -> pairs += expected[i++] to actual[j++]
                j == actual.size || i < expected.size && gain[i][j] == gain[i + 1][j] -> pairs += expected[i++] to null
                else -> pairs += null to actual[j++]
            }
        }
        return pairs
    }

    private fun report(truth: ScreenTruth, pairs: List<Pair<TruthItem?, ChatMessage?>>, title: String?) {
        if (truth.title != title && truth.title != null) println("  标题：${truth.title} → $title")
        pairs.forEach { (want, got) ->
            when {
                want == null -> println("  多出：[${got!!.speaker}] ${got.text}")
                !want.complete -> Unit
                got == null -> println("  漏掉：[${want.speaker}] ${want.text}")
                want.speaker != got.speaker.name.lowercase() -> println("  认错人：${want.speaker} → ${got.speaker} ${got.text}")
                clean(want.text) != clean(got.text) -> println("  字不同：${want.text}\n        → ${got.text}")
            }
            if (want?.name != null && got != null && want.name != got.name) println("  昵称：${want.name} → ${got.name}")
        }
    }

    /** 折行处的换行不算错，全角半角标点不算错。 */
    private fun clean(text: String) = java.text.Normalizer.normalize(text, java.text.Normalizer.Form.NFKC).filterNot(Char::isWhitespace)

    private companion object {
        const val MATCH = 0.5f
    }
}
