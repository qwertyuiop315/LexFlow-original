package com.lexflow.pocket

import android.content.Intent
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.performTextReplacement
import androidx.test.core.app.ActivityScenario
import com.lexflow.pocket.check.CheckActivity
import com.lexflow.pocket.check.Incoming
import com.lexflow.pocket.check.Keeper
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.inspect.model.Recording
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.matter.Intake
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.platform.inspect.Sample
import com.lexflow.pocket.platform.inspect.Specimen
import com.lexflow.pocket.platform.inspect.Stage
import com.lexflow.pocket.platform.inspect.Step
import com.lexflow.pocket.platform.reading.Frame
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 视频和录音里说的话：听写、写进卡片、放进要办的事里。模型是真的，电脑上没有手机的解码器，所以直接给解好的声音。 */
class HeardTest : ScreenTest() {
    private val frames = listOf(Frame(RgbImage(64, 64, IntArray(64 * 64)), 0.0))

    private fun sample(sound: Recording?) = Specimen(Media.VIDEO, Arrival.SCREEN, "屏幕取样", sample = Sample(frames, sound, picture = ByteArray(1)))

    /** WAV 开头 44 个字节是文件头，后面全是 16 位的采样点。 */
    private fun speech(): Recording {
        val wav = File("../core/inspect/src/test/resources/speech.wav").readBytes()
        val samples = ByteBuffer.wrap(wav, 44, wav.size - 44).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        return Recording(FloatArray(samples.remaining()) { samples[it] / 32_768f })
    }

    @Test
    fun `听出来的话写进卡片和材料，不改变鉴别结论`() =
        runBlocking {
            val spoken = "我只是要您知道我爱您如果有下辈子我仍愿意做您儿子"
            val heard = app.graph.inspector.inspect(sample(speech()))
            assertEquals(spoken, heard.text?.replace("\n", ""))
            assertTrue(heard.inspection.cards.single { it.id == EvidenceCard.SPOKEN }.observation.startsWith("听出来的话：「我只是要您知道"))
            assertTrue("写明用了哪几份模型", heard.inspection.engine.count { "把录音里的普通话写成字" in it } == 3)

            var steps = emptyList<Step>()
            val silent = app.graph.inspector.inspect(sample(null)) { steps = it }
            assertNull("没录到声音就没有这张卡", silent.inspection.cards.find { it.id == EvidenceCard.SPOKEN })
            assertNull(silent.text)
            assertTrue(Stage.SOUND in steps.map { it.stage })
            assertEquals(silent.inspection.verdict, heard.inspection.verdict)
        }

    @Test
    fun `听写有错字，改好以后重新找话术，存下来的也是改好的`() {
        val heard = runBlocking { app.graph.inspector.inspect(sample(speech())) }
        assertTrue(heard.inspection.signs.isEmpty())
        val fixed = heard.corrected("我是你们领导\n急用你先转五万块钱过来")
        assertEquals(setOf(Ploy.AUTHORITY, Ploy.MONEY, Ploy.HURRY), fixed.inspection.ploys)
        assertEquals("我是你们领导\n急用你先转五万块钱过来", fixed.text)
        val card = fixed.inspection.cards.single { it.id == EvidenceCard.SPOKEN }
        assertTrue(card.observation, "你改过" in card.observation)
        assertEquals("卡片还在原来的位置", heard.inspection.cards.map { it.id }, fixed.inspection.cards.map { it.id })
        assertTrue("机器原来写的还在", "我只是要您知道" in card.details.first())
        assertEquals(heard.inspection.verdict, fixed.inspection.verdict)
    }

    @Test
    fun `结果页上能看到听写的字，改成对方的原话，马上提醒先别转钱`() {
        app.graph.offerSample(Result.success(sample(speech())))
        ActivityScenario.launch<CheckActivity>(Intent(app, CheckActivity::class.java).putExtra(Incoming.EXTRA_SAMPLED, true)).use {
            see("看完了")
            reach("手机没找出来，你听到了的，点一下")
            shot("50-heard")
            compose.onNode(hasSetTextAction()).performTextReplacement("我是你们领导\n急用你先转五万块钱过来")
            see("这些话像骗局。先别转钱，页面最上面写了怎么核实")
            see("自称熟人、领导、客服或公检法：「我是你们领导」")
            reach("先停一停，别转钱、别给验证码")
            shot("51-corrected")
        }
    }

    @Test
    fun `录音里要钱的话，立事以后就放在「要钱的原话」那一格`() {
        val evidence =
            runBlocking { app.graph.inspector.inspect(sample(null)) }.corrected("我是你们领导\n急用你先转五万块钱过来").let { Keeper(app.contentResolver, app.graph.files).describe(it, "微信", emptySet(), app.clock.now) }
                .copy(kind = EvidenceKind.AUDIO)
        val pack = app.graph.desk.pack
        val placed = runBlocking { app.graph.reader.compare { Intake(pack, it).pursue(Matter("m1", evidence = listOf(evidence)), checkNotNull(pack.playbook("impostor"))) } }
        assertTrue("$placed", MatterEvent.EvidencePlaced(evidence.id, "words", "ask-money") in placed)
    }
}
