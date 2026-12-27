package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.inspect.Reading
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict
import kotlin.math.max
import kotlin.math.roundToInt
import kotlinx.serialization.Serializable

/** 录音里的一段，时间按秒算。不能打分的写明原因。 */
@Serializable
data class VoiceSegment(val start: Double, val end: Double, val score: Double?, val skipped: String? = null)

/** 听声音的读数。[seconds] 是听了多长，[whole] 表示是不是整段都听了。 */
@Serializable
data class VoiceReading(val seconds: Double, val segments: List<VoiceSegment>, val whole: Boolean = true) : Reading {
    private val scored get() = segments.filter { it.score != null }
    private val scores get() = Scores(segments.mapNotNull { it.score })

    /** 打了分的时间占多少。相邻两段有重叠，重叠的只算一次。 */
    val coverage: Double
        get() {
            var until = 0.0
            return scored.sumOf { segment -> (segment.end - max(segment.start, until)).also { until = segment.end } } / seconds
        }

    /** 打了分的时间不到一半，说不了整段录音。 */
    val enough: Boolean get() = scored.isNotEmpty() && coverage >= 0.5

    /** 有几段很像合成的，又有几段完全不像。 */
    val split: Boolean get() = scores.split

    override val verdict: Verdict? get() = if (enough) scores.verdict else null

    override val cards get() = listOf(card())

    private fun card() =
        EvidenceCard(
            id = "model-voice",
            basis = if (enough) Basis.MODEL else Basis.QUALITY,
            observation = observation(),
            support =
                when {
                    !enough -> "能听清的说话声不够，支持不了任何判断。"
                    split -> "可能只有一部分是合成的，也可能是模型拿不准。可以先核对分数高的那几段。"
                    verdict == Verdict.CLUES -> "声音里有和训练样本中合成、变声录音相似的痕迹，可以作为进一步核实的理由。"
                    verdict == Verdict.NOTHING -> "没听出合成或变声的痕迹。这不等于是本人说的：新的仿声工具，它可能听不出来。"
                    else -> "支持不了任何一边。有更清楚的原录音，可以换来再听一次。"
                },
            limit =
                "这是模型给的分数，不是概率。它是用英文合成语音训练的，对中文、电话录音和转发压缩过的语音没有充分验证。" +
                    (if (whole) "" else "录音很长，只听了前 ${VoiceModel.LONGEST_SECONDS / 60} 分钟。") + "不能单独说明是 AI 仿声，也听不出说话的是谁。",
            details = segments.map { "${moment(it.start)} 到 ${moment(it.end)} " + (it.score?.let(::points) ?: "没有打分，${it.skipped}") },
        )

    private fun observation(): String =
        when {
            segments.isEmpty() -> "声音不到 1 秒，太短了，没有打分。"
            !enough -> "每 4 秒听一段，只有 ${(coverage * 100).roundToInt()}% 的时间能打分，其余的声音太轻、爆音或没什么人说话。"
            split -> "每 4 秒听一段，听声音的模型前后说法不一：${scores.high} 段在 0.8 分以上，${scores.low} 段在 0.2 分以下。"
            else -> "每 4 秒听一段，听声音的模型给 ${scored.size} 段打了分，中位数是 ${points(checkNotNull(scores.median))}。满分 1 分，越高越像合成或变声。"
        }
}
