package com.lexflow.pocket.evaluate

import com.lexflow.pocket.inspect.model.PictureModel
import com.lexflow.pocket.inspect.model.Scores
import com.lexflow.pocket.inspect.model.WritingModel
import com.lexflow.pocket.model.Verdict
import java.io.File
import kotlin.math.abs
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * 一份材料的一个版本，由 evaluation/inspect/prepare.py 备好。
 *
 * [ai] 是材料公开时标明的真伪。[desktop] 是电脑端代码用同一份权重算的分数，[full] 是画面模型没压小以前的分数。
 */
@Serializable
data class Material(
    val id: String,
    val kind: String,
    val ai: Boolean,
    val group: String,
    val version: String,
    val files: List<String> = emptyList(),
    val text: String = "",
    val desktop: List<Double?> = emptyList(),
    val full: List<Double> = emptyList(),
)

/** 四种结果各有几份。[none] 是没打成分的。 */
@Serializable
data class Tally(val clues: Int, val nothing: Int, val unclear: Int, val none: Int) {
    override fun toString() = "有线索 $clues，没看出 $nothing，说不准 $unclear，没打分 $none"
}

/** 一类材料的一个版本测下来怎样。[changed] 是结论和原件不同的份数，[drift] 是分数平均差多少。 */
@Serializable
data class VersionResult(val kind: String, val version: String, val auc: Double, val ai: Tally, val real: Tally, val changed: Int, val drift: Double)

/** 视频原件按来源分开看。[medians] 是每个视频的中位数，从低到高。 */
@Serializable
data class GroupResult(val group: String, val ai: Boolean, val tally: Tally, val medians: List<Double>)

/** 逐帧、逐篇和另一份分数比，差多少。 */
@Serializable
data class Difference(val kind: String, val against: String, val count: Int, val mean: Double, val max: Double)

/** [millis] 是看一帧、读一篇要多少毫秒，取中位数。 */
@Serializable
data class ModelReport(val versions: List<VersionResult>, val videos: List<GroupResult>, val differences: List<Difference>, val millis: Map<String, Double>)

/** 用手机上的同一份代码跑一遍，看分得开多少、转存以后还准不准、和电脑端差多少。 */
class ModelBenchmark(private val pictures: PictureModel, private val writings: WritingModel) {
    private class Outcome(val material: Material, val scores: List<Double?>, val millis: Double) {
        val summary = Scores(scores.filterNotNull())
    }

    fun run(list: File): ModelReport {
        val outcomes = Json.decodeFromString<List<Material>>(list.readText()).map(::look)
        val (videos, texts) = outcomes.partition { it.material.kind == "picture" }
        return ModelReport(
            versions = versions(videos) + versions(texts),
            videos = groups(videos.filter { it.material.version == ORIGINAL }),
            differences = listOf(difference("picture", "电脑端代码", videos) { it.desktop }, difference("picture", "压小以前", videos) { it.full }, difference("writing", "电脑端代码", texts) { it.desktop }),
            millis = mapOf("picture" to videos, "writing" to texts).mapValues { (_, found) -> found.map { it.millis }.sorted()[found.size / 2] },
        )
    }

    private fun look(material: Material): Outcome {
        val frames = material.files.map { loadImage(File(it)) }
        val started = System.nanoTime()
        val scores = if (frames.isEmpty()) listOf(writings.read(material.text).score) else frames.map(pictures::score)
        return Outcome(material, scores, (System.nanoTime() - started) / 1e6 / scores.size)
    }

    private fun versions(outcomes: List<Outcome>): List<VersionResult> {
        val originals = outcomes.filter { it.material.version == ORIGINAL }.associateBy { it.material.id }
        return outcomes.groupBy { it.material.version }.map { (version, found) ->
            val (ai, real) = found.partition { it.material.ai }
            val pairs = found.map { originals.getValue(it.material.id) to it }
            VersionResult(
                kind = found.first().material.kind,
                version = version,
                auc = auc(ai, real),
                ai = tally(ai),
                real = tally(real),
                changed = pairs.count { (before, after) -> before.summary.verdict != after.summary.verdict },
                drift = distances(pairs.map { (before, after) -> before.scores to after.scores }).average(),
            )
        }
    }

    private fun groups(originals: List<Outcome>): List<GroupResult> =
        originals.groupBy { it.material.group to it.material.ai }.map { (group, found) -> GroupResult(group.first, group.second, tally(found), found.mapNotNull { it.summary.median }.sorted()) }

    private fun difference(kind: String, against: String, outcomes: List<Outcome>, other: (Material) -> List<Double?>): Difference {
        val pairs = outcomes.filter { other(it.material).isNotEmpty() }.map { it.scores to other(it.material) }
        check(pairs.all { (here, there) -> here.map { it == null } == there.map { it == null } }) { "有的材料只有一边打了分" }
        val distances = distances(pairs)
        return Difference(kind, against, distances.size, distances.average(), distances.max())
    }

    /** 两边都打了分的，差多少。 */
    private fun distances(pairs: List<Pair<List<Double?>, List<Double?>>>): List<Double> =
        pairs.flatMap { (one, other) -> one.zip(other) }.mapNotNull { (a, b) -> if (a == null || b == null) null else abs(a - b) }

    private fun tally(outcomes: List<Outcome>): Tally {
        val counts = outcomes.groupingBy { it.summary.verdict }.eachCount().withDefault { 0 }
        return Tally(counts.getValue(Verdict.CLUES), counts.getValue(Verdict.NOTHING), counts.getValue(Verdict.UNCLEAR), counts.getValue(null))
    }

    /** 随便拿一份 AI 的和一份真的，AI 那份分数更高的机会有多大。0.5 等于瞎猜。 */
    private fun auc(ai: List<Outcome>, real: List<Outcome>): Double {
        val low = real.mapNotNull { it.summary.median }
        return ai.mapNotNull { it.summary.median }.map { one -> low.map { other -> if (one > other) 1.0 else if (one == other) 0.5 else 0.0 }.average() }.average()
    }

    private companion object {
        const val ORIGINAL = "原件"
    }
}
