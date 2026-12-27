package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.inspect.Judge
import com.lexflow.pocket.inspect.Reading
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.ocr.Tensor
import com.lexflow.pocket.ocr.TensorModel
import java.nio.FloatBuffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 分数怎么变成结论和卡片。不装载权重。 */
class ReadingsTest {
    private val Reading.card get() = cards.single()

    private fun video(vararg scores: Double) = PictureReading(scores.mapIndexed { index, score -> FrameScore(score, index * 10.0) })

    private fun recording(vararg scores: Double?) =
        VoiceReading(scores.size * 4.0, scores.mapIndexed { index, score -> VoiceSegment(index * 4.0, index * 4.0 + 4, score, "声音太轻".takeIf { score == null }) })

    @Test
    fun `中位数到了线上才下结论，中间的说不准`() {
        assertEquals(Verdict.CLUES, video(0.8, 0.8, 0.5).verdict)
        assertEquals(Verdict.NOTHING, video(0.2, 0.0, 0.5).verdict)
        assertEquals(Verdict.UNCLEAR, video(0.79, 0.79, 0.79).verdict)
        assertEquals("双数取中间两个的平均", Verdict.UNCLEAR, video(0.5, 0.7, 0.8, 0.9).verdict)
    }

    @Test
    fun `有的帧高有的帧低，不下结论，卡片说清各有几帧`() {
        val reading = video(0.99, 0.95, 0.9, 0.9, 0.1, 0.05)
        assertTrue(reading.split)
        assertEquals(Verdict.UNCLEAR, reading.verdict)
        val card = reading.card
        assertTrue(card.observation, "4 帧在 0.8 分以上，2 帧在 0.2 分以下" in card.observation)
        assertEquals("0:40 这一帧 0.10 分", card.details[4])
    }

    @Test
    fun `录音能打分的时间不到一半，算没听成，分数再高也不下结论`() {
        val reading = recording(0.99, null, null)
        assertFalse(reading.enough)
        assertNull(reading.verdict)
        assertTrue(reading.card.observation, "33%" in reading.card.observation)
        assertEquals("0:04 到 0:08 没有打分，声音太轻", reading.card.details[1])
        assertEquals("刚好一半算够", Verdict.CLUES, recording(0.99, null).verdict)
    }

    @Test
    fun `重叠的两段只算一次时间`() {
        val reading = VoiceReading(12.0, listOf(VoiceSegment(0.0, 4.0, 0.9), VoiceSegment(2.0, 6.0, 0.9), VoiceSegment(8.0, 12.0, null, "爆音太多")))
        assertEquals(0.5, reading.coverage, 1e-9)
    }

    @Test
    fun `画面太小、录音不到一秒，都不打分`() {
        val untouched =
            object : TensorModel {
                override fun run(input: FloatBuffer, shape: LongArray): Tensor = error("不该运行")

                override fun run(inputs: Map<String, Tensor>): List<Tensor> = error("不该运行")

                override fun metadata(key: String): String? = null

                override fun close() = Unit
            }
        assertNull(PictureModel(untouched).score(RgbImage(31, 400, IntArray(31 * 400))))
        val reading = VoiceModel(SpeechFinder(untouched), untouched).read(Recording(FloatArray(15_999)))
        assertNull(reading.verdict)
        assertTrue(reading.card.observation, "不到 1 秒" in reading.card.observation)
    }

    @Test
    fun `没打成分的读数不下结论，不会盖住别的依据`() {
        listOf(PictureReading(emptyList()), recording(null, null), WritingReading(12, null)).forEach { assertNull("$it", it.verdict) }
        assertEquals(Verdict.NOTHING, Judge.decide(listOf(PictureReading(listOf(FrameScore(0.01))), recording(null, null)), Arrival.SHARED).verdict)
    }

    @Test
    fun `录音太长只听了前面的，卡片上写明`() {
        assertTrue("只听了前 5 分钟" in recording(0.5).copy(whole = false).card.limit)
        assertFalse("只听了前 5 分钟" in recording(0.5).card.limit)
    }

    @Test
    fun `每张卡都说明分数不是概率，没看出来也不说是真的`() {
        val nothing = listOf(PictureReading(listOf(FrameScore(0.01))), video(0.01, 0.02), recording(0.01, 0.02), WritingReading(200, 0.01))
        val others = listOf(PictureReading(emptyList()), PictureReading(listOf(FrameScore(0.9))), recording(null, null), recording(0.5, 0.6), WritingReading(200, 0.9), WritingReading(12, null))
        nothing.forEach { reading ->
            assertEquals(Verdict.NOTHING, reading.verdict)
            assertTrue(reading.card.support, "不等于" in reading.card.support || "说明不了什么" in reading.card.support)
        }
        (nothing + others).map { it.card }.forEach { card ->
            assertEquals(Basis.MODEL, card.basis)
            assertTrue(card.limit, "不是概率" in card.limit)
        }
    }
}
