package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.inspect.Judge
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** 怎么分句，听写的结果怎么写进卡片。不装载权重。 */
class DictationTest {
    /** 按步写出有人说话的把握，`#` 是在说话，`.` 是没有。 */
    private fun sentences(steps: String) = Dictation.sentences(FloatArray(steps.length) { if (steps[it] == '#') 0.9f else 0.1f })

    @Test
    fun `停顿半秒才算另一句，换气不断开`() {
        val breath = "#".repeat(10) + ".".repeat(15) + "#".repeat(10)
        assertEquals(listOf(0..34), sentences(breath))
        val pause = "#".repeat(10) + ".".repeat(16) + "#".repeat(10)
        assertEquals(listOf(0..9, 26..35), sentences(pause))
    }

    @Test
    fun `一闪而过的声音不当成说话，没人说话就一句也没有`() {
        assertEquals(listOf(40..47), sentences("#".repeat(7) + ".".repeat(33) + "#".repeat(8)))
        assertEquals(emptyList<IntRange>(), sentences(".".repeat(50)))
        assertEquals(emptyList<IntRange>(), sentences(""))
    }

    @Test
    fun `念出来的号码写成数字，平常说的数不动`() {
        assertEquals("你记一下13800138000马上回我", Dictation.digits("你记一下幺三八零零幺三八零零零马上回我"))
        assertEquals("二零二六年有三四个人", Dictation.digits("二零二六年有三四个人"))
    }

    @Test
    fun `念号码时停一下，前后接成一个号码；不是号码的不接`() {
        val phone = listOf(Spoken(0.0, 2.0, "我的号码是幺三八零零"), Spoken(2.6, 4.0, "幺三八零零零"), Spoken(6.5, 8.0, "三天内打给我"))
        assertEquals(listOf("我的号码是幺三八零零幺三八零零零", "三天内打给我"), Dictation.joined(phone).map { it.text })
        assertEquals(0.0 to 4.0, Dictation.joined(phone).first().let { it.from to it.until })
        val talk = listOf(Spoken(0.0, 1.0, "先转五万"), Spoken(1.6, 3.0, "三天就还"))
        assertEquals(talk, Dictation.joined(talk))
    }

    @Test
    fun `听写不支持任何结论，只把话写进卡片，并说明会听错`() {
        val spoken = SpokenReading(listOf(Spoken(1.0, 3.0, "我是你领导"), Spoken(65.0, 68.0, "先转五万块钱过来")), 70.0, whole = true)
        assertEquals("我是你领导\n先转五万块钱过来", spoken.text)
        val card = spoken.cards.single()
        assertEquals("听出来的话：「我是你领导，先转五万块钱过来」", card.observation)
        assertEquals(listOf("0:01 我是你领导", "1:05 先转五万块钱过来"), card.details)
        assertTrue(card.limit, "可能有错字" in card.limit && "以原录音为准" in card.limit && "听不出声音是不是合成的" in card.limit)
        val picture = PictureReading(listOf(FrameScore(0.01)))
        assertEquals(Verdict.NOTHING, Judge.decide(listOf(picture, spoken), Arrival.SHARED).verdict)
        assertEquals("只有录音，没有别的依据", Verdict.UNCLEAR, Judge.decide(listOf(spoken), Arrival.SHARED).verdict)
    }

    @Test
    fun `没听全的写明听了多久，话太长的只先放开头`() {
        val long = SpokenReading(listOf(Spoken(0.0, 300.0, "说".repeat(100))), 300.0, whole = false).cards.single()
        assertTrue(long.observation, long.observation.startsWith("录音很长，只听了前 5:00。") && "说…」" in long.observation)
        assertTrue("全文在细节里", "说".repeat(100) in long.details.single())
        val silent = SpokenReading(emptyList(), 12.0, whole = true).cards.single()
        assertEquals("没听出有人说普通话。", silent.observation)
        assertEquals(emptyList<String>(), silent.details)
    }

    @Test
    fun `用户改过的以用户为准，机器原来写的留在细节里`() {
        val fixed = SpokenReading(listOf(Spoken(2.0, 4.0, "先赚五万块钱过来")), 5.0).copy(corrected = "先转五万块钱过来")
        assertEquals("先转五万块钱过来", fixed.text)
        assertEquals("里面说的话，你改过或补过：「先转五万块钱过来」", fixed.cards.single().observation)
        assertEquals(listOf("0:02 先赚五万块钱过来"), fixed.cards.single().details)
    }
}
