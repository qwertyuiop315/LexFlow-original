package com.lexflow.pocket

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
import com.lexflow.pocket.platform.inspect.Sample
import com.lexflow.pocket.platform.inspect.Specimen
import com.lexflow.pocket.platform.inspect.Stage
import com.lexflow.pocket.platform.inspect.Step
import com.lexflow.pocket.platform.reading.Frame
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import javax.sound.sampled.AudioSystem
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment

/** 视频和录音里说的话：听写、写进卡片、放进要办的事里。模型是真的，电脑上没有手机的解码器，所以直接给解好的声音。 */
@RunWith(RobolectricTestRunner::class)
class HeardTest {
    private val app = RuntimeEnvironment.getApplication() as TestApp
    private val frames = listOf(Frame(RgbImage(64, 64, IntArray(64 * 64)), 0.0))

    private fun sample(sound: Recording?) = Specimen(Media.VIDEO, Arrival.SCREEN, "屏幕取样", sample = Sample(frames, sound))

    private fun speech(): Recording =
        AudioSystem.getAudioInputStream(File("../core/inspect/src/test/resources/speech.wav")).use { sound ->
            val samples = ByteBuffer.wrap(sound.readBytes()).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
            Recording(FloatArray(samples.remaining()) { samples[it] / 32_768f })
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
    fun `录音里要钱的话，立事以后就放在「要钱的原话」那一格`() {
        val evidence =
            runBlocking { app.graph.inspector.inspect(sample(null)) }.let { Keeper(app.contentResolver, app.graph.files).describe(it, "微信", emptySet(), app.clock.now) }
                .copy(kind = EvidenceKind.AUDIO, text = "我是你们领导\n急用你先转五万块钱过来")
        val pack = app.graph.desk.pack
        val placed = runBlocking { app.graph.reader.compare { Intake(pack, it).pursue(Matter("m1", evidence = listOf(evidence)), checkNotNull(pack.playbook("impostor"))) } }
        assertTrue("$placed", MatterEvent.EvidencePlaced(evidence.id, "words", "ask-money") in placed)
    }
}
