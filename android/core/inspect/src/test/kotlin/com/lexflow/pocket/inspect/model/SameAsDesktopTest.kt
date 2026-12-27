package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.ocr.OnnxModel
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.security.MessageDigest
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * 手机端和电脑端对同一份材料要给出同样的分数。
 *
 * 权重就是随安装包发布的那几份，期望值由 evaluation/inspect/reference.py 用电脑端原有的 Python 代码算出。
 */
class SameAsDesktopTest {
    @Test
    fun `画面：缩放和取整逐位相同，分数也相同`() =
        PictureModel(model("community-forensics-int8.onnx")).use { model ->
            listOf(
                Picture(1000, 700, 5, 0.993538, "46c2e51767dd52304f7d6588d4641d7e23ba364b567dc9c341393b961d172d51"),
                Picture(640, 480, 5, 0.433535, "82552a8d188a8d300b2fd9903d15ff0bce3beeae2036267e56d7e39db624cb9b"),
                Picture(300, 420, 2, 0.187542, "8fa1a14582289e986381cf37371980f199c9ca62a005a70540f89727db65e8c8"),
                Picture(3000, 4000, 9, 0.000935, "145f3b95507f1bcc27bc7d958a8a63e89a1596364d4331b7d71e8b61d9c1dd76"),
                Picture(1500, 40, 1, 0.026673, "d05b712440191e62383b3aabee22b8a1a40637d608e6b768f31cab68f751b315"),
            ).forEach { expected ->
                val image = Samples.pattern(expected.width, expected.height, expected.scale)
                assertEquals("$expected", expected.prepared, digest(model.prepared(image)))
                assertEquals("$expected", expected.score, checkNotNull(model.score(image)), 0.01)
            }
        }

    @Test
    fun `声音：哪里有人说话、每一段的分数、哪一段不打分都相同`() =
        VoiceModel(SpeechFinder(model("silero_vad.onnx")), model("aasist.onnx")).use { model ->
            val long = model.read(Recording(Samples.voice(seconds = 8.2, spoken = 4.5)))
            assertEquals(listOf(0.0, 2.01875, 4.0375, 4.1625), long.segments.map { it.start })
            assertEquals(0.999978, checkNotNull(long.segments[0].score), 1e-6)
            assertEquals(0.999854, checkNotNull(long.segments[1].score), 1e-6)
            assertEquals(listOf(null, null, "说话声太少", "说话声太少"), long.segments.map { it.skipped })
            assertEquals(0.7386, long.coverage, 1e-4)
            val short = model.read(Recording(Samples.voice(seconds = 2.0, spoken = 2.0))).segments.single()
            assertEquals("不够 4 秒的，重复到够长再听", 0.999983, checkNotNull(short.score), 1e-6)
        }

    @Test
    fun `说话的把握随时间变化，和电脑端一致`() =
        SpeechFinder(model("silero_vad.onnx")).use { finder ->
            val talking = finder.listen(Samples.voice(seconds = 8.2, spoken = 4.5))
            val expected = floatArrayOf(0.0633f, 0.9831f, 0.9654f, 0.8938f, 0.8606f, 0.6469f, 0.7699f, 0.7243f, 0.0214f, 0.0151f, 0.0077f, 0.0042f, 0.0025f)
            expected.forEachIndexed { index, value -> assertEquals("第 $index 个", value, talking[index * 20], 1e-3f) }
        }

    @Test
    fun `文字：每一条的分数都相同，字数不够的不打分`() {
        val model = Json.decodeFromString<WritingModel>(resource("cn.json").decodeToString())
        val texts = Json.decodeFromString<Map<String, String>>(resource("writing.json").decodeToString())
        fun score(name: String) = model.read(texts.getValue(name)).score
        assertEquals(0.97076, checkNotNull(score("像 AI 写的论文摘要")), 1e-6)
        assertEquals(0.004169, checkNotNull(score("随手写的日常")), 1e-6)
        assertEquals(0.001311, checkNotNull(score("夹着空白、表情和生僻字")), 1e-6)
        assertNull(score("不到八十个字"))
    }

    private data class Picture(val width: Int, val height: Int, val scale: Int, val score: Double, val prepared: String)

    private fun model(name: String) = OnnxModel(resource(name), threads = 2)

    private fun resource(name: String) = checkNotNull(javaClass.classLoader.getResourceAsStream(name)) { "缺少 $name" }.use { it.readBytes() }

    private fun digest(values: FloatBuffer): String {
        val bytes = ByteBuffer.allocate(values.remaining() * Float.SIZE_BYTES).order(ByteOrder.LITTLE_ENDIAN).also { it.asFloatBuffer().put(values) }
        return MessageDigest.getInstance("SHA-256").digest(bytes.array()).joinToString("") { "%02x".format(it) }
    }
}
