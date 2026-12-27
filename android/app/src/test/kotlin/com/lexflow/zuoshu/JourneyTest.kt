package com.lexflow.zuoshu

import android.content.Intent
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onNodeWithText
import androidx.core.content.IntentCompat
import androidx.test.core.app.ActivityScenario
import com.lexflow.zuoshu.matter.Outcome
import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.SpeechAct
import com.lexflow.zuoshu.platform.storage.TrafficRow
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.robolectric.Shadows.shadowOf

/** 从收到一句「周五前退你」到钱到账，完整走一遍。 */
class JourneyTest : ScreenTest() {
    private fun matter() = runBlocking { desk.matters().single() }

    @Test
    fun `一笔押金从答应到到账`() {
        // 12 月 1 日晚，房东答应周五前退押金，截图分享进来。
        share("deposit-promise").use {
            see("有个前提")
            shot("01-review")
            compose.onNodeWithText("房东李姐").assertIsDisplayed()
            tap("记下来，12 月 4 日（周五）提醒我")
            see("记下了")
            shot("02-saved")
        }
        val matter = matter()
        assertEquals(listOf("房东李姐", "rent-deposit"), listOf(matter.counterpart, matter.playbook))
        assertEquals(LocalDate.of(2026, 12, 4) to Money.yuan(2800), matter.due to matter.outstanding)

        // 过了说好的日子还没到账：看办法、写提醒、确认后发出。
        app.clock.now = LocalDateTime.of(2026, 12, 5, 9, 30)
        ActivityScenario.launch(MainActivity::class.java).use {
            see("兑现了吗")
            shot("03-home-overdue")
            tap("还没有")
            see("有哪些办法")
            shot("04-matter")
            tap("看看怎么说")
            see("写好给我看")
            shot("05-option")
            tap("写好给我看")
            see("金额、日期和法条都核对过了")
            shot("06-draft")
            tap("核对后发送")
            see("就这样发出去？")
            shot("07-confirm")
            tap("确认，去选应用")
            see("发出去了吗？")
            val chooser = generateSequence { shadowOf(app).nextStartedActivity }.first { it.action == Intent.ACTION_CHOOSER }
            val sent = checkNotNull(IntentCompat.getParcelableExtra(chooser, Intent.EXTRA_INTENT, Intent::class.java)?.getStringExtra(Intent.EXTRA_TEXT))
            assertTrue(sent, "2800" in sent && "12月4日" in sent)
            tap("记下来")
            see("等房东李姐回复")
            shot("08-waiting")
        }

        // 等回复的工夫，把合同照片直接分享到这件事上。
        share("deposit-lease", matter.id).use {
            see("当作材料存进去")
            shot("09-attach")
            tap("存进这件事")
            see("记下了")
            shot("10-attached")
        }

        // 第二天对方说要扣钱：认出是同一件事，办法跟着变。
        app.clock.now = LocalDateTime.of(2026, 12, 6, 10, 32)
        share("deposit-reply").use {
            see("的后续")
            shot("11-follow")
            tap("记下来，看看怎么应对")
            see("因为这次的新情况")
            see("推荐的办法从「先提醒一次」换成「让对方把扣的钱一笔一笔说清楚」")
            shot("12-changes")
        }
        assertEquals(SpeechAct.PARTIAL, matter().replies.last().act)
        // 答应的话、合同和这次的回复，各自放进了该放的那一块。
        assertEquals(setOf("terms", "relation", "asked"), matter().placements.map { it.element }.toSet())
        openMatter(matter.id).use {
            see("有哪些办法")
            shot("13-after-reply")
            scrollTo("证据拼图")
            shot("14-puzzle")
            scrollTo("留了底")
            shot("15-timeline")
        }

        // 12 月 9 日钱到账，了结。
        app.clock.now = LocalDateTime.of(2026, 12, 9, 12, 0)
        openMatter(matter.id).use {
            press("更多")
            tap("已经兑现了")
            tap("都收到了")
            waitFor("记下已经收到") { matter().outcome?.outcome == Outcome.KEPT }
        }
        assertEquals(Money.ZERO, matter().outstanding)
        ActivityScenario.launch(MainActivity::class.java).use {
            tap("了结的 1 件")
            see("已兑现")
            shot("16-settled")
        }
        assertEquals(null, runBlocking { app.graph.store.firstBroken(matter.id) })
        // 从头到尾没有联过网，离开手机的只有确认过的那句提醒。
        val ledger = app.graph.ledger
        assertEquals(emptyList<TrafficRow>() to listOf("发送文字"), runBlocking { ledger.traffic.first() to ledger.entries.first().map { it.action } })
    }
}
