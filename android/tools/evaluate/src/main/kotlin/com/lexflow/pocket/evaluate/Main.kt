package com.lexflow.pocket.evaluate

import com.lexflow.pocket.chat.ChatLayoutReader
import com.lexflow.pocket.inspect.model.PictureModel
import com.lexflow.pocket.inspect.model.WritingModel
import com.lexflow.pocket.model.Box
import com.lexflow.pocket.model.Transcript
import com.lexflow.pocket.ocr.DetectorConfig
import com.lexflow.pocket.ocr.TextReader
import java.io.File
import java.time.LocalDateTime
import kotlin.system.exitProcess
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

private val PRETTY = Json { prettyPrint = true }

/** 鉴别和听写用的权重，就是随安装包发布的那几份。 */
private val OWN_WEIGHTS = Weights(File("android/platform/models"))

private const val USAGE = """
用法：
  read <图片>           打印识别到的每一行和还原出的对话
  screens <截图目录>    测文字识别与版面还原
  privacy <截图目录>    测打码：文字和截图里的号码遮全了没有（截图用 render.mjs --private 1 生成）
  laws <测评题.json>    测用大白话找法条，比较只看字面、只看意思和两者结合
  models <材料.json>    测看画面和看写作风格的模型（材料用 evaluation/inspect/prepare.py 备好）
  speech <材料.json>    测听写（材料用 evaluation/inspect/speech.py 备好）
  ploys <语料.tsv>      测骗局提醒（语料用 evaluation/ploys/prepare.py 备好）
    --weights 目录      识别权重所在目录，默认 backend/models/ocr；鉴别权重固定用仓库里的
    --short 736         检测时短边缩放到多少像素
    --threads 4         推理线程数
    --confidence 0.5    低于这个把握的行不要
    --report 文件.json  把结果写成 JSON
    --verbose           逐张打印差异
    --knowledge 目录    知识包所在目录，默认 backend/app/data/everyday
"""

fun main(arguments: Array<String>) {
    val command = arguments.firstOrNull()
    val target = arguments.getOrNull(1)?.let(::File)
    val options = Options(arguments.drop(2))
    when {
        command == "screens" && target != null -> screens(target, options)
        command == "privacy" && target != null -> privacy(target, options)
        command == "read" && target != null -> read(target, options)
        command == "laws" && target != null ->
            LawBenchmark(File(options["knowledge"] ?: "backend/app/data/everyday"), options.has("verbose")).run(target).forEach(::println)
        command == "models" && target != null -> models(target, options)
        command == "speech" && target != null -> speech(target, options)
        command == "ploys" && target != null -> ploys(target, options)
        else -> {
            println(USAGE.trim())
            exitProcess(2)
        }
    }
}

private fun reader(options: Options): TextReader {
    val weights = Weights(File(options["weights"] ?: "backend/models/ocr"))
    val config = DetectorConfig(shortSide = options["short"]?.toInt() ?: DetectorConfig().shortSide)
    return weights.reader(options["threads"]?.toInt() ?: 4, config, options["confidence"]?.toFloat() ?: 0.5f)
}

private fun read(file: File, options: Options) {
    val image = loadImage(file)
    val lines = reader(options).read(image)
    lines.forEach { println("%.2f  %s".format(it.confidence, it)) }
    val transcript = ChatLayoutReader().read(image, lines, LocalDateTime.now())
    println("—— ${transcript.title}${if (transcript.group) "（群聊）" else ""}")
    transcript.messages.forEach { println("${it.speaker}\t${it.time ?: ""}\t${it.name ?: ""}\t${it.text}") }
    options.report(ReadReport(lines.map { ReadLine(it.text, it.box, it.confidence) }, transcript))
}

@Serializable
private data class ReadLine(val text: String, val box: Box, val confidence: Float)

@Serializable
private data class ReadReport(val lines: List<ReadLine>, val transcript: Transcript)

private fun screens(directory: File, options: Options) {
    val scores = ScreensBenchmark(reader(options), options.has("verbose")).run(directory)
    scores.forEach { (label, score) -> println("$label  ${score.summary()}") }
    options.report(scores)
}

private fun privacy(directory: File, options: Options) {
    val (scores, harm) = PrivacyBenchmark(reader(options), options.has("verbose")).run(directory)
    scores.forEach { (label, score) -> println("$label  ${score.summary()}") }
    println(harm.summary())
    options.report(scores)
}

private fun models(list: File, options: Options) {
    val writing = Json.decodeFromString<WritingModel>(File("services/ai-origin/models/cn.json").readText())
    val report = PictureModel(OWN_WEIGHTS.model("picture", options["threads"]?.toInt() ?: 4)).use { ModelBenchmark(it, writing).run(list) }
    report.versions.forEach { println("%s %s  AUC %.3f  AI：%s  真：%s  结论变了 %d  平均差 %.3f".format(it.kind, it.version, it.auc, it.ai, it.real, it.changed, it.drift)) }
    report.videos.forEach { println("${it.group}（${if (it.ai) "AI" else "真"}）  ${it.tally}  ${it.medians.map { median -> "%.2f".format(median) }}") }
    report.differences.forEach { println("${it.kind} 和${it.against}比 ${it.count} 个分数，平均差 %.6f，最大差 %.6f".format(it.mean, it.max)) }
    println("每帧、每篇用时（毫秒，中位数）：${report.millis}")
    options.report(report)
}

private fun speech(list: File, options: Options) {
    val report = SpeechBenchmark(OWN_WEIGHTS).run(list)
    report.versions.forEach { println("%s  %d 段 %d 字，错 %d 字，字错率 %.1f%%".format(it.version, it.count, it.characters, it.errors, 100 * it.rate)) }
    println("和官方程序写得一样的 ${report.same} 段，官方的字错率 %.1f%%".format(100 * report.official))
    println("听 ${report.seconds} 秒：装载 ${report.loadingMillis} 毫秒，听写 ${report.listeningMillis} 毫秒，多占 ${report.megabytes} MB 内存")
    options.report(report)
}

private fun ploys(corpus: File, options: Options) {
    val report = PloyBenchmark.run(corpus)
    for ((half, scores) in listOf("报数用的一半" to report.held, "改规则用的一半" to report.rules)) {
        println(half)
        scores.forEach { println("  %s  %d 条，先停 %d，先核实 %d，有提醒 %.1f%%（%.1f%%～%.1f%%）".format(it.kind, it.total, it.stop, it.check, 100 * it.alerted, 100 * it.interval[0], 100 * it.interval[1])) }
    }
    options.report(report)
}

private class Options(private val arguments: List<String>) {
    operator fun get(name: String): String? = arguments.indexOf("--$name").takeIf { it >= 0 }?.let { arguments.getOrNull(it + 1) }

    fun has(name: String): Boolean = "--$name" in arguments

    inline fun <reified T> report(result: T) {
        get("report")?.let { File(it).writeText(PRETTY.encodeToString(result)) }
    }
}
