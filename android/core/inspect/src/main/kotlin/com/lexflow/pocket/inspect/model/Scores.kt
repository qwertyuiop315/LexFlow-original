package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.model.Verdict
import java.util.Locale

/**
 * 几帧画面或几段声音的分数，0 到 1，越高越像 AI 做的。
 *
 * 分数没有校准过，不是概率。两条线沿用电脑端的展示区间，中间的不下判断。
 */
internal class Scores(private val values: List<Double>) {
    val high = values.count { it >= HIGH }
    val low = values.count { it <= LOW }

    /** 有的很高、有的很低，合起来说不出一个结论。 */
    val split = high > 0 && low > 0

    val median: Double? = values.sorted().let { if (it.isEmpty()) null else (it[(it.size - 1) / 2] + it[it.size / 2]) / 2 }

    /** 一个分数都没有，就是没看成，不下结论。 */
    val verdict: Verdict? =
        when {
            median == null -> null
            split -> Verdict.UNCLEAR
            median >= HIGH -> Verdict.CLUES
            median <= LOW -> Verdict.NOTHING
            else -> Verdict.UNCLEAR
        }

    companion object {
        const val HIGH = 0.8
        const val LOW = 0.2
    }
}

/** 卡片里的分数写两位小数，再细没有意义。 */
internal fun points(score: Double): String = String.format(Locale.ROOT, "%.2f 分", score)

/** 视频或录音里的时间，如「1:05」。 */
internal fun moment(seconds: Double): String = String.format(Locale.ROOT, "%d:%02d", seconds.toInt() / 60, seconds.toInt() % 60)
