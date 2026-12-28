package com.lexflow.pocket

import android.net.Uri
import androidx.test.platform.app.InstrumentationRegistry
import com.lexflow.pocket.check.Samples
import com.lexflow.pocket.desk.SelfCheck
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.platform.inspect.Specimen
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** 鉴别用手机自己的处理器跑，结论要和电脑上一致，用时写进报告。 */
class SpeedOnPhoneTest : PhoneTest() {
    /** 只有图片里写着标识。语音和消息都没写明，如实说没法判断，靠里面说的话来提醒。 */
    @Test
    fun 自带样例的结论和电脑上一致() = runBlocking {
        val found = Samples.entries.associateWith { app.graph.inspector.inspect(it.open(app)) }
        assertEquals(mapOf(Samples.PICTURE to Verdict.DECLARED, Samples.VOICE to Verdict.UNCLEAR, Samples.WORDS to Verdict.UNCLEAR), found.mapValues { it.value.inspection.verdict })
        assertTrue("催转账的消息要认出骗局话术", found.getValue(Samples.WORDS).inspection.signs.isNotEmpty())
        assertTrue("语音要听得出字来", found.getValue(Samples.VOICE).spoken?.text.orEmpty().isNotEmpty())
    }

    @Test
    fun 量一量这台手机要用多久() = runBlocking {
        val check = SelfCheck.run(app.graph)
        report("self-check.json").writeText(PRETTY.encodeToString(check))
        val slowest = check.samples.maxOf { it.whole }
        assertTrue("看一份样例用了 $slowest 毫秒，太久了", slowest < SLOWEST)
        assertTrue("放掉模型后占用要降下来：$check", check.restingBytes < check.memoryBytes)
    }

    /** 自带样例都不大。平常看得多的是整屏截图和带声音的视频，另外量。头一遍含装载模型的时间，单独记。 */
    @Test
    fun 整屏截图和半分钟视频要用多久() = runBlocking {
        val times =
            listOf("uncle-new-number.png", "Screenshot_20261201_201530.jpg", "clip.mp4").associateWith { name ->
                val specimen = material(name)
                app.graph.reader.release()
                val first = app.graph.inspector.inspect(specimen)
                if (name == "clip.mp4") assertTrue("视频里的话要听得出来", first.spoken?.text.orEmpty().isNotEmpty())
                val rest = List(SelfCheck.ROUNDS) { app.graph.inspector.inspect(specimen).inspection.millis }.sorted()
                mapOf("first" to first.inspection.millis, "fastest" to rest.first(), "middle" to rest[rest.size / 2], "slowest" to rest.last())
            }
        report("bigger-files.json").writeText(PRETTY.encodeToString(times))
        assertTrue("看一份用了太久：$times", times.values.all { it.getValue("middle") < SLOWEST })
    }

    /** 测试包里的素材，解到缓存里再当普通文件看。 */
    private fun material(name: String): Specimen {
        val copy = app.cacheDir.resolve(name)
        InstrumentationRegistry.getInstrumentation().context.assets.open(name).use { from -> copy.outputStream().use(from::copyTo) }
        return Specimen.file(app.contentResolver, Uri.fromFile(copy), Arrival.SHARED)
    }

    private companion object {
        /** 模拟器比真机慢得多，这里只防止突然慢好几倍。真机的目标是 5 秒以内。 */
        const val SLOWEST = 20_000L
        val PRETTY = Json { prettyPrint = true }
    }
}
