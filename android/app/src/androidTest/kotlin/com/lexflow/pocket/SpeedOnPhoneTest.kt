package com.lexflow.pocket

import com.lexflow.pocket.check.Samples
import com.lexflow.pocket.desk.SelfCheck
import com.lexflow.pocket.model.Verdict
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** 鉴别用手机自己的处理器跑，结论要和电脑上一致，用时写进报告。 */
class SpeedOnPhoneTest : PhoneTest() {
    @Test
    fun 自带的几份样例都看得出写明是_AI() = runBlocking {
        val found = Samples.entries.associateWith { app.graph.inspector.inspect(it.open(app)).inspection.verdict }
        assertEquals(Samples.entries.associateWith { Verdict.DECLARED }, found)
    }

    @Test
    fun 量一量这台手机要用多久() = runBlocking {
        val check = SelfCheck.run(app.graph)
        report("self-check.json").writeText(PRETTY.encodeToString(check))
        val slowest = check.samples.maxOf { it.whole }
        assertTrue("看一份样例用了 $slowest 毫秒，太久了", slowest < SLOWEST)
        assertTrue("放掉模型后占用要降下来：$check", check.restingBytes < check.memoryBytes)
    }

    private companion object {
        /** 模拟器比真机慢得多，这里只防止突然慢好几倍。真机的目标是 5 秒以内。 */
        const val SLOWEST = 20_000L
        val PRETTY = Json { prettyPrint = true }
    }
}
