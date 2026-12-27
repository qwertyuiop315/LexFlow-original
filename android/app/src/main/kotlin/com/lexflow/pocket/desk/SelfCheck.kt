package com.lexflow.pocket.desk

import android.os.Build
import android.os.Debug
import com.lexflow.pocket.Graph
import com.lexflow.pocket.check.Samples
import com.lexflow.pocket.matter.LawSearch
import com.lexflow.pocket.platform.inspect.Step
import kotlin.system.measureTimeMillis
import kotlinx.serialization.Serializable

/** 一份样例从头看到尾用了多久，[stages] 是每一步的，单位毫秒，都取几遍的中位数。 */
@Serializable
data class SampleTime(val name: String, val whole: Long, val stages: List<Pair<String, Long>>)

/** 性能自检的结果，全部是在这台手机上用自带样例实测的。 */
@Serializable
data class SelfCheck(
    val phone: String,
    val system: String,
    val samples: List<SampleTime>,
    val searching: Long,
    /** 模型都装着的时候。 */
    val memoryBytes: Long,
    /** 放掉模型以后。 */
    val restingBytes: Long,
) {
    companion object {
        const val ROUNDS = 5
        private val QUESTIONS = listOf("别人用我的脸做视频", "AI 仿我的声音带货", "转账以后怎么报警", "平台不处理投诉", "文章被 AI 洗稿")

        /** 头一遍含装载模型的时间，不计入，和平时连着看几份的感觉一致。 */
        suspend fun run(graph: Graph): SelfCheck {
            val samples =
                Samples.entries.map { sample ->
                    val specimen = sample.open(graph.context)
                    graph.inspector.inspect(specimen)
                    val rounds =
                        List(ROUNDS) {
                            var steps = emptyList<Step>()
                            val whole = graph.inspector.inspect(specimen) { steps = it }.inspection.millis
                            whole to steps
                        }
                    val stages = rounds.first().second.map { it.stage }
                    SampleTime(sample.title, median(rounds.map { it.first }), stages.map { stage -> stage.label to median(rounds.map { (_, steps) -> steps.first { it.stage == stage }.millis }) })
                }
            graph.reader.compare { LawSearch(graph.desk.pack, it).search(QUESTIONS.first()) }
            return SelfCheck(
                phone = "${Build.MANUFACTURER} ${Build.MODEL}",
                system = "Android ${Build.VERSION.RELEASE}",
                samples = samples,
                searching = median(QUESTIONS.map { question -> measureTimeMillis { graph.reader.compare { LawSearch(graph.desk.pack, it).search(question) } } }),
                memoryBytes = memory(),
                restingBytes = graph.reader.release().let { memory() },
            )
        }

        private fun median(times: List<Long>): Long = times.sorted()[times.size / 2]

        private fun memory(): Long {
            Runtime.getRuntime().gc()
            return Debug.getPss() * 1024
        }
    }
}
