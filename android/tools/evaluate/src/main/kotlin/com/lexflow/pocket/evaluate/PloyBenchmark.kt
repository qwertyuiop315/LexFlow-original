package com.lexflow.pocket.evaluate

import com.lexflow.pocket.language.PloyReader
import com.lexflow.pocket.model.Alarm
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.PloySign
import com.lexflow.pocket.model.alarm
import java.io.File
import kotlin.math.sqrt
import kotlinx.serialization.Serializable

/** 骗局提醒：诈骗话术提醒了多少，普通短信误报了多少。语料每行是「哪一半、哪一类、原文」，用制表符隔开。 */
object PloyBenchmark {
    private const val HARMLESS = "普通短信"

    fun run(corpus: File): PloyReport {
        val read =
            corpus.readLines().map { line ->
                val (half, kind, text) = line.split('\t', limit = 3)
                Read(half, kind, PloyReader.read(text))
            }
        return PloyReport(held = tally(read.filter { it.half == "held" }), rules = tally(read.filter { it.half == "rules" }))
    }

    private fun tally(read: List<Read>): List<PloyScore> =
        read.groupBy { it.kind }.map { (kind, group) -> score(kind, group) } + score("四类诈骗合计", read.filter { it.kind != HARMLESS })

    private fun score(kind: String, group: List<Read>): PloyScore {
        val levels = group.groupingBy { alarm(it.signs) }.eachCount()
        val stop = levels[Alarm.STOP] ?: 0
        val check = levels[Alarm.CHECK] ?: 0
        val ploys = group.flatMap { it.signs }.groupingBy { it.ploy }.eachCount().toSortedMap()
        return PloyScore(kind, group.size, stop, check, interval(stop + check, group.size), ploys)
    }

    /** 提醒了多大比例，95% 的 Wilson 区间。 */
    private fun interval(hit: Int, total: Int): List<Double> {
        val z = 1.96
        val p = hit.toDouble() / total
        val middle = p + z * z / (2 * total)
        val spread = z * sqrt(p * (1 - p) / total + z * z / (4.0 * total * total))
        return listOf(middle - spread, middle + spread).map { it / (1 + z * z / total) }
    }

    private class Read(val half: String, val kind: String, val signs: List<PloySign>)
}

/** 一类话里，[stop] 条拦下来，[check] 条提醒核实。 */
@Serializable
data class PloyScore(val kind: String, val total: Int, val stop: Int, val check: Int, val interval: List<Double>, val ploys: Map<Ploy, Int>) {
    val alerted: Double get() = (stop + check).toDouble() / total
}

/** [held] 没参与改规则，只用来报数。 */
@Serializable
data class PloyReport(val held: List<PloyScore>, val rules: List<PloyScore>)
