package com.lexflow.pocket.inspect.model

import com.lexflow.pocket.ocr.OnnxModel
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.security.MessageDigest
import kotlinx.serialization.json.Json
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * 手机端和电脑端对同一份材料要给出同样的分数，听写要和官方程序写得一样。
 *
 * 权重就是随安装包发布的那几份，期望值由 evaluation/inspect/reference.py 用电脑端原有的 Python 代码算出。
 */
class SameAsDesktopTest {
    @Test
    fun `画面：缩放和取整逐位相同，分数也相同`() =
        PictureModel(model("community-forensics-int8.onnx")).use { model ->
            listOf(
                Picture(1000, 700, 5, 0.972921, "46c2e51767dd52304f7d6588d4641d7e23ba364b567dc9c341393b961d172d51"),
                Picture(640, 480, 5, 0.122643, "82552a8d188a8d300b2fd9903d15ff0bce3beeae2036267e56d7e39db624cb9b"),
                Picture(300, 420, 2, 0.289963, "8fa1a14582289e986381cf37371980f199c9ca62a005a70540f89727db65e8c8"),
                Picture(3000, 4000, 9, 0.000958, "145f3b95507f1bcc27bc7d958a8a63e89a1596364d4331b7d71e8b61d9c1dd76"),
                Picture(1500, 40, 1, 0.000949, "d05b712440191e62383b3aabee22b8a1a40637d608e6b768f31cab68f751b315"),
            ).forEach { expected ->
                val image = Samples.pattern(expected.width, expected.height, expected.scale)
                assertEquals("$expected", expected.prepared, digest(model.prepared(image)))
                assertEquals("$expected", expected.score, checkNotNull(model.score(image)), 1e-4)
            }
        }

    @Test
    fun `说话的把握随时间变化，和电脑端一致`() =
        SpeechFinder(model("silero_vad.onnx")).use { finder ->
            val talking = finder.listen(Samples.voice(seconds = 8.2, spoken = 4.5))
            val expected = floatArrayOf(0.0633f, 0.9831f, 0.9654f, 0.8938f, 0.8606f, 0.6469f, 0.7699f, 0.7243f, 0.0214f, 0.0151f, 0.0077f, 0.0042f, 0.0025f)
            expected.forEachIndexed { index, value -> assertEquals("第 $index 个", value, talking[index * 20], 1e-3f) }
        }

    @Test
    fun `听写：每一格、每个音高的响度都和官方算法一致`() {
        val expected = Json.decodeFromString<Map<String, List<Float>>>(resource("spectrum.json").decodeToString())
        val spectrum = Spectrum.of(Samples.voice(seconds = 0.7, spoken = 0.5))
        val moments = spectrum.map { it.average().toFloat() }
        val bands = List(Spectrum.BANDS) { band -> spectrum.map { it[band] }.average().toFloat() }
        assertArrayEquals(expected.getValue("格").toFloatArray(), moments.toFloatArray(), 1e-3f)
        assertArrayEquals(expected.getValue("音高").toFloatArray(), bands.toFloatArray(), 1e-3f)
    }

    @Test
    fun `听写：一句真人录音，写出来的字和官方程序相同，时间也对得上`() {
        val spoken = Samples.speech(resource("speech.wav"))
        val quiet = FloatArray(2 * Recording.RATE)
        val reading =
            Dictation(SpeechFinder(model("silero_vad.onnx")), SpeechModel(model("zipformer-zh-encoder.onnx"), model("zipformer-zh-decoder.onnx"), model("zipformer-zh-joiner.onnx")))
                .use { it.listen(Recording(quiet + spoken + quiet)) }
        assertEquals("我只是要您知道我爱您如果有下辈子我仍愿意做您儿子", reading.text.replace("\n", ""))
        assertEquals("前面空了两秒", 2.0, reading.lines.first().from, 0.6)
        assertEquals("说到末尾", 8.2, reading.lines.last().until, 0.6)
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
