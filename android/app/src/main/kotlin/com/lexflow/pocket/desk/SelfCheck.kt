package com.lexflow.pocket.desk

import android.os.Build
import android.os.Debug
import com.lexflow.pocket.Graph
import com.lexflow.pocket.matter.LawSearch
import com.lexflow.pocket.platform.reading.Images
import java.time.LocalDateTime
import kotlin.system.measureTimeMillis
import kotlinx.serialization.Serializable

/** 性能自检的结果，全部是在这台手机上用自带的样例截图实测的。时间单位是毫秒，几次的结果从快到慢排。 */
@Serializable
data class SelfCheck(
    val phone: String,
    val system: String,
    val picture: String,
    val loading: Long,
    val reading: List<Long>,
    val understanding: List<Long>,
    val searching: List<Long>,
    /** 三个模型都装着的时候。 */
    val memoryBytes: Long,
    /** 放掉模型以后。 */
    val restingBytes: Long,
) {
    companion object {
        private const val SAMPLE = "sample/chat.png"
        private const val ROUNDS = 5
        private val QUESTIONS = listOf("押金不退怎么办", "老板拖欠工资", "网购商家不退款", "办了卡店跑了", "朋友借钱不还")

        /** 先放掉模型，才量得出头一次装载要多久；理解和检索的头一次含装载，不计入。 */
        suspend fun run(graph: Graph): SelfCheck {
            val reader = graph.reader
            val sample = graph.context.assets.open(SAMPLE).use { Images.decode(it.readBytes()) }
            val now = LocalDateTime.now(graph.clock)
            reader.release()
            val transcript = reader.read(listOf(sample), now).stitched.transcript
            val loading = checkNotNull(reader.lastTime).loadingMillis
            reader.understand(transcript, null)
            return SelfCheck(
                phone = "${Build.MANUFACTURER} ${Build.MODEL}",
                system = "Android ${Build.VERSION.RELEASE}",
                picture = "${sample.width}×${sample.height}",
                loading = loading,
                reading = List(ROUNDS) { reader.read(listOf(sample), now).let { checkNotNull(reader.lastTime).readingMillis } }.sorted(),
                understanding = List(ROUNDS) { measureTimeMillis { reader.understand(transcript, null) } }.sorted(),
                searching = QUESTIONS.map { question -> measureTimeMillis { reader.compare { LawSearch(graph.desk.pack, it).search(question) } } }.sorted(),
                memoryBytes = memory(),
                restingBytes = reader.release().let { memory() },
            )
        }

        private fun memory(): Long {
            Runtime.getRuntime().gc()
            return Debug.getPss() * 1024
        }
    }
}
