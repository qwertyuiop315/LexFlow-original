package com.lexflow.pocket.evaluate

import com.lexflow.pocket.inspect.model.Dictation
import com.lexflow.pocket.inspect.model.Recording
import com.lexflow.pocket.inspect.model.SpeechFinder
import com.lexflow.pocket.inspect.model.SpeechModel
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import javax.sound.sampled.AudioSystem
import kotlin.system.measureTimeMillis
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** 一段录音的一个版本，由 evaluation/inspect/speech.py 备好。[text] 是原话，[official] 是官方程序听原件写出来的。 */
@Serializable
data class Utterance(val id: String, val version: String, val file: String, val text: String, val official: String? = null)

/** 一个版本听下来怎样。[errors] 是写错、漏写和多写的字数，[rate] 是它占原话字数 [characters] 的几成，也就是字错率。 */
@Serializable
data class DictationResult(val version: String, val count: Int, val characters: Int, val errors: Int, val rate: Double)

/**
 * [same] 是不分句、整段听时，和官方程序写得一字不差的段数，[official] 是官方程序的字错率。
 * 其余几项是听一段 [seconds] 秒的录音要多久，和整个程序因此多占的内存。
 */
@Serializable
data class DictationReport(val versions: List<DictationResult>, val same: Int, val official: Double, val seconds: Int, val loadingMillis: Long, val listeningMillis: Long, val megabytes: Int)

/** 用手机上的同一份代码听写，看写错多少字、转存以后差多少、和官方程序是不是一样。和手机上一样只用一个线程。 */
class SpeechBenchmark(private val weights: Weights) {
    fun run(list: File): DictationReport {
        val before = memory("VmRSS")
        val finder: SpeechFinder
        val model: SpeechModel
        val loading =
            measureTimeMillis {
                finder = SpeechFinder(weights.model("speech", threads = 1))
                model = SpeechModel(weights.model("dictation-encoder", threads = 1), weights.model("dictation-decoder", threads = 1), weights.model("dictation-joiner", threads = 1))
            }
        return Dictation(finder, model).use { dictation ->
            val utterances = Json.decodeFromString<List<Utterance>>(list.readText())
            val originals = utterances.filter { it.official != null }
            val long = Recording(originals.take(LONG / 4).map(::samples).reduce(FloatArray::plus).copyOf(LONG * Recording.RATE))
            dictation.listen(Recording(samples(originals.last()))) // 先热身，第一次总要慢一些
            val listening = measureTimeMillis { dictation.listen(long) }
            val used = memory("VmHWM") - before
            DictationReport(
                versions = utterances.groupBy { it.version }.map { (version, found) -> result(version, found.map { it.text to dictation.listen(Recording(samples(it))).text }) },
                same = originals.count { model.write(samples(it)) == it.official },
                official = result("官方", originals.map { it.text to it.official.orEmpty() }).rate,
                seconds = LONG,
                loadingMillis = loading,
                listeningMillis = listening,
                megabytes = used / 1024,
            )
        }
    }

    private fun samples(utterance: Utterance): FloatArray =
        AudioSystem.getAudioInputStream(File(utterance.file)).use { sound ->
            val samples = ByteBuffer.wrap(sound.readBytes()).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
            FloatArray(samples.remaining()) { samples[it] / 32_768f }
        }

    private fun result(version: String, pairs: List<Pair<String, String>>): DictationResult {
        val characters = pairs.sumOf { (spoken, _) -> spoken.length }
        val errors = pairs.sumOf { (spoken, written) -> distance(spoken, written.replace("\n", "")) }
        return DictationResult(version, pairs.size, characters, errors, errors.toDouble() / characters)
    }

    /** 最少改几个字，才能把一句变成另一句。 */
    private fun distance(one: String, other: String): Int {
        var row = IntArray(other.length + 1) { it }
        one.forEachIndexed { index, character ->
            val next = IntArray(row.size).also { it[0] = index + 1 }
            for (at in other.indices) next[at + 1] = minOf(row[at + 1] + 1, next[at] + 1, row[at] + if (character == other[at]) 0 else 1)
            row = next
        }
        return row.last()
    }

    /** 这个程序占了多少内存，单位 KB。只有 Linux 上读得到。 */
    private fun memory(item: String): Int = File("/proc/self/status").readLines().first { it.startsWith(item) }.filter(Char::isDigit).toInt()

    private companion object {
        /** 拿来计时的录音有多少秒。 */
        const val LONG = 30
    }
}
