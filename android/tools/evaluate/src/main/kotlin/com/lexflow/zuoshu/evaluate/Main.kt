package com.lexflow.zuoshu.evaluate

import com.lexflow.zuoshu.chat.ChatLayoutReader
import com.lexflow.zuoshu.model.Box
import com.lexflow.zuoshu.model.Transcript
import com.lexflow.zuoshu.ocr.DetectorConfig
import com.lexflow.zuoshu.ocr.TextReader
import java.io.File
import java.time.LocalDateTime
import kotlin.system.exitProcess
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

private val PRETTY = Json { prettyPrint = true }

private const val USAGE = """
用法：
  read <图片>           打印识别到的每一行和还原出的对话
  screens <截图目录>    测文字识别与版面还原
  privacy <截图目录>    测打码：文字和截图里的号码遮全了没有（截图用 render.mjs --private 1 生成）
  laws <测评题.json>    测用大白话找法条，比较只看字面、只看意思和两者结合
    --weights 目录      识别权重所在目录，默认 backend/models/ocr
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
        else -> {
            println(USAGE.trim())
            exitProcess(2)
        }
    }
}

private fun reader(options: Options): TextReader {
    val weights = OcrWeights(File(options["weights"] ?: "backend/models/ocr"))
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

private class Options(private val arguments: List<String>) {
    operator fun get(name: String): String? = arguments.indexOf("--$name").takeIf { it >= 0 }?.let { arguments.getOrNull(it + 1) }

    fun has(name: String): Boolean = "--$name" in arguments

    inline fun <reified T> report(result: T) {
        get("report")?.let { File(it).writeText(PRETTY.encodeToString(result)) }
    }
}
