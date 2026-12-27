package com.lexflow.pocket.inspect.model

import kotlin.math.max
import kotlin.math.min

/** 把录音里的话写下来：先找出有人说话的地方，再一句一句听。没人说话的地方不听，省时间，也免得把杂音写成字。 */
class Dictation(private val finder: SpeechFinder, private val model: SpeechModel) : AutoCloseable {
    /** 每听一句之前先叫一次 [beforeEach]，用户不想等了可以在这里停下。 */
    fun listen(recording: Recording, beforeEach: () -> Unit = {}): SpokenReading {
        val lines =
            sentences(finder.listen(recording.samples)).map { steps ->
                beforeEach()
                val from = max(0, steps.first * SpeechFinder.STEP - MARGIN)
                val until = min(recording.samples.size, (steps.last + 1) * SpeechFinder.STEP + MARGIN)
                Spoken(from.toDouble() / Recording.RATE, until.toDouble() / Recording.RATE, model.write(recording.samples.copyOfRange(from, until)))
            }
        return SpokenReading(joined(lines.filter { it.text.isNotEmpty() }).map { it.copy(text = digits(it.text)) }, recording.seconds, recording.whole)
    }

    override fun close() = listOf(finder, model).forEach(AutoCloseable::close)

    companion object {
        /** 每一步是 32 毫秒。停顿够半秒就算另一句，不到四分之一秒的声音不像说话。 */
        private const val PAUSE = 16
        private const val SHORTEST = 8
        private const val TALKING = 0.5f

        /** 前后各多听 0.2 秒，字头字尾的轻声不会被切掉。 */
        private const val MARGIN = Recording.RATE / 5

        private const val DIGITS = "零一二三四五六七八九幺"

        /** 五个以上连着念的数字才是号码，「三四个人」「二零二六年」不动。 */
        private val NUMBER = Regex("[$DIGITS]{5,}")

        /** 报号码的人常常念几位停一下。前一句末尾和后一句开头都是数字，又隔得不久，就接起来，免得半截号码漏过脱敏。 */
        private const val DICTATING = 2.0

        internal fun joined(lines: List<Spoken>): List<Spoken> =
            lines.fold(emptyList()) { found, line ->
                val last = found.lastOrNull()
                val same = last != null && last.text.last() in DIGITS && line.text.first() in DIGITS && line.from - last.until <= DICTATING
                if (last == null || !same) found + line else found.dropLast(1) + Spoken(last.from, line.until, last.text + line.text)
            }

        /** 念出来的手机号、验证码写成阿拉伯数字：看得清楚，分享前脱敏也认得出来。 */
        internal fun digits(text: String): String = NUMBER.replace(text) { found -> found.value.map { if (it == '幺') 1 else DIGITS.indexOf(it) }.joinToString("") }

        /** 按每一步有人说话的把握 [chances] 分句，返回每句的头一步和末一步。 */
        internal fun sentences(chances: FloatArray): List<IntRange> {
            val found = mutableListOf<IntRange>()
            chances.forEachIndexed { step, chance ->
                if (chance < TALKING) return@forEachIndexed
                val last = found.lastOrNull()
                if (last != null && step - last.last <= PAUSE) found[found.lastIndex] = last.first..step else found += step..step
            }
            return found.filter { it.last - it.first + 1 >= SHORTEST }
        }
    }
}
