package com.lexflow.zuoshu

import androidx.test.platform.app.InstrumentationRegistry
import com.lexflow.zuoshu.desk.SelfCheck
import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.platform.reading.Images
import java.time.LocalDateTime
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** 识别用手机自己的处理器跑，结果要和电脑上一致，用时写进报告。 */
class SpeedOnPhoneTest : PhoneTest() {
    @Test
    fun 四张聊天截图里的金额都读得对() = runBlocking {
        val expected = mapOf("deposit-promise" to 2800L, "wage-promise" to 1860L, "refund-promise" to 259L, "loan-promise" to 1500L)
        val found =
            expected.mapValues { (picture, _) ->
                val image = InstrumentationRegistry.getInstrumentation().context.assets.open("$picture.png").use { Images.decode(it.readBytes()) }
                val transcript = app.graph.reader.read(listOf(image), LocalDateTime.of(2026, 12, 1, 20, 15)).stitched.transcript
                app.graph.reader.understand(transcript, null).promises.firstNotNullOfOrNull { it.amount }
            }
        assertEquals(expected.mapValues { Money.yuan(it.value) }, found)
    }

    @Test
    fun 量一量这台手机要用多久() = runBlocking {
        val check = SelfCheck.run(app.graph)
        report("self-check.json").writeText(PRETTY.encodeToString(check))
        assertTrue("读一张截图用了 ${check.reading} 毫秒，太久了", check.reading.first() < SLOWEST)
        assertTrue("放掉模型后占用要降下来：$check", check.restingBytes < check.memoryBytes)
    }

    private companion object {
        /** 模拟器比真机慢得多，这里只防止突然慢好几倍。真机的目标是 3 秒以内。 */
        const val SLOWEST = 20_000L
        val PRETTY = Json { prettyPrint = true }
    }
}
