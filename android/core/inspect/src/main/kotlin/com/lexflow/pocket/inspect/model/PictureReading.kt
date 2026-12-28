package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.inspect.Reading
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict
import kotlinx.serialization.Serializable

/** 一帧画面的分数。[seconds] 是它在视频里的时间，图片没有。 */
@Serializable
data class FrameScore(val score: Double, val seconds: Double? = null)

/** 看画面的读数。图片只有一帧；视频是等间隔取的几帧，分数都留着，忽高忽低也看得出来。 */
@Serializable
data class PictureReading(val frames: List<FrameScore>) : Reading {
    private val scores get() = Scores(frames.map { it.score })
    private val video get() = frames.any { it.seconds != null }

    /** 有几帧很像 AI 图，又有几帧完全不像。 */
    val split: Boolean get() = scores.split

    override val verdict: Verdict? get() = scores.verdict

    override val cards get() = listOf(card())

    private fun card() =
        EvidenceCard(
            id = "model-picture",
            basis = if (frames.isEmpty()) Basis.QUALITY else Basis.MODEL,
            observation = observation(),
            support =
                when {
                    frames.isEmpty() -> "没有打分，支持不了任何判断。"
                    split -> "可能只有一部分画面是 AI 做的，也可能是模型拿不准。可以先核对分数高的那几处。"
                    verdict == Verdict.CLUES -> "画面里有和训练样本中 AI 图相似的痕迹，可以作为进一步核实的理由。"
                    verdict == Verdict.NOTHING -> "没看出 AI 图常有的痕迹。这不等于是真的：近两年的视频工具做的画面，它多半认不出来。"
                    else -> "支持不了任何一边。有更清楚的原文件，可以换来再看一次。"
                },
            limit =
                "这是模型给的分数，不是概率。压缩、滤镜、翻拍都会影响分数，它也只看画面正中的一块" +
                    (if (video) "，没取到的地方没有看。" else "。") + "不能单独说明是 AI 做的，更不能说明是谁做的。",
            details = frames.mapNotNull { frame -> frame.seconds?.let { "${moment(it)} 这一帧 ${points(frame.score)}" } },
        )

    private fun observation(): String {
        val middle = scores.median ?: return "画面太小，看画面的模型用不上。"
        if (!video) return "看画面的模型给了 ${points(middle)}。满分 1 分，越高越像 AI 图。"
        val spread = "${scores.high} 帧在 0.8 分以上，${scores.low} 帧在 0.2 分以下"
        return "从视频里等间隔取了 ${frames.size} 帧，" +
            if (split) "看画面的模型前后说法不一：$spread。" else "看画面的模型给的分数，中位数是 ${points(middle)}，$spread。满分 1 分，越高越像 AI 图。"
    }
}
