package com.lexflow.pocket

import android.content.Intent
import androidx.core.content.IntentCompat
import androidx.test.core.app.ActivityScenario
import com.lexflow.pocket.matter.Outcome
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.platform.storage.TrafficRow
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.robolectric.Shadows.shadowOf

/** 从刷到一张用了自己脸的海报，到对方删掉，完整走一遍。 */
class JourneyTest : ScreenTest() {
    private fun matter() = runBlocking { desk.matters().single() }

    @Test
    fun `脸被拿去卖货，从看依据到对方删掉`() {
        // 海报分享进来。画面模型没看出痕迹，文件里的国标标识能当场查实。
        share("poster.jpg").use {
            see("看完了")
            see("写明是 AI 生成")
            shot("01-checked")
            tap("看看该怎么办")
            see("这件事和你有什么关系？")
            shot("02-situations")
            tap("我的脸或声音被 AI 用了")
            waitFor("记下了") { runBlocking { desk.matters() }.isNotEmpty() }
        }
        val id = matter().id
        assertEquals("likeness", matter().playbook)
        assertEquals(Verdict.DECLARED, matter().finding?.verdict)

        // 朋友的聊天截图能证明「别人认得出是你」，从分享面板直接存到这件事上，链接自动填好。
        share("friend-saw.png", id).use {
            see("接着「")
            tap("补一份材料")
            tap("记下来")
            see("记下了")
            shot("03-attached")
        }
        assertEquals(2, matter().evidence.size)
        assertEquals("朋友的称呼记下来，交给别人看之前换成代号", listOf("小林"), matter().evidence.last().people)
        assertTrue("写明按哪一版规则查的", matter().evidence.first().inspection!!.engine.any { "GB 45438" in it })

        openMatter(id).use {
            see("你的脸或声音被拿去做什么了？")
            shot("04-first-question")
            tap("拿去卖东西、打广告")
            see("先录屏，把证据固定下来")
            shot("05-analysis")
            tap("办法")
            see("现在推荐")
            shot("06-ways")
            tap("材料")
            see("证据拼图")
            shot("07-materials")
            // 先存证，再去说。对方一听到风声就可能删掉。
            tap("看看存什么")
            see("从手机桌面开始录屏")
            tap("已经办了，记一笔")
            waitFor("记下已经录好") { matter().actions.any { it.option == "keep" } }
            tap("办法")
            scrollTo("发消息要求对方删掉")
            tap("发消息要求对方删掉")
            see("写好给我看")
            shot("08-option")
            tap("写好给我看")
            see("金额、日期和法条都核对过了")
            shot("09-draft")
            tap("核对后发送")
            see("就这样发出去？")
            shot("10-confirm")
            tap("确认，去选应用")
            see("发出去了吗？")
            val chooser = generateSequence { shadowOf(app).nextStartedActivity }.first { it.action == Intent.ACTION_CHOOSER }
            val sent = checkNotNull(IntentCompat.getParcelableExtra(chooser, Intent.EXTRA_INTENT, Intent::class.java)?.getStringExtra(Intent.EXTRA_TEXT))
            assertTrue(sent, "没有同意过" in sent && "删" in sent)
            assertFalse("模板没有填完", "{{" in sent)
            tap("记下来")
            waitFor("记下已经发了") { matter().pending != null }
            // 写稿页关掉、回到这件事，看到在等谁、等到哪天，才算走完这一步。
            see("回话，到")
            shot("11-waiting")
        }

        // 第二天对方说只删一条、不赔：认出是同一件事，办法跟着变。
        app.clock.now = LocalDateTime.of(2026, 12, 2, 10, 32)
        share("shop-reply.png", id).use {
            see("这话是什么意思？")
            shot("12-reply")
            tap("记下来")
            see("因为这次的新情况")
            see("换成「发一份正式的书面要求」")
            shot("13-changes")
        }
        assertEquals(1, matter().replies.size)
        openMatter(id).use {
            see("分析")
            tap("经过")
            shot("14-course")
            press("更多")
            tap("解决了")
            waitFor("记下已经解决") { matter().outcome?.outcome == Outcome.SOLVED }
        }
        assertEquals(LocalDate.of(2026, 12, 2), matter().outcome?.on)
        ActivityScenario.launch(MainActivity::class.java).use {
            tap("了结的 1 件")
            see("解决了")
            shot("15-settled")
        }
        assertEquals("记录一条不少", null, runBlocking { app.graph.store.firstBroken(id) })
        // 从头到尾没有联过网，离开手机的只有确认过的那条消息。
        val ledger = app.graph.ledger
        assertEquals(emptyList<TrafficRow>() to listOf("发送文字"), runBlocking { ledger.traffic.first() to ledger.entries.first().map { it.action } })
    }

    @Test
    fun `像骗局的聊天，不管是不是 AI 都先拦一下，再打反诈专线`() {
        share("uncle-new-number.png").use {
            see("先停一停，别转钱、别给验证码")
            shot("16-stop-first")
            tap("拨 96110 问一问")
            see("打这个电话？")
            tap("确认，去拨号")
            waitFor("打开拨号界面") { generateSequence { shadowOf(app).nextStartedActivity }.any { it.action == Intent.ACTION_DIAL && it.data.toString() == "tel:96110" } }
            tap("发给家人")
            see("把这份文件发出去？")
            shot("19-card-stop")
            tap("再想想")
            tap("看看该怎么办")
            tap("有人冒充熟人、领导或客服找我")
            waitFor("记下了") { runBlocking { desk.matters() }.isNotEmpty() }
        }
        assertTrue("要钱的原话就在这张截图里，不用再催用户去存", matter().placements.any { it.slot == "ask-money" })
        openMatter(matter().id).use {
            see("钱转出去了吗？")
            shot("17-impostor")
        }
    }

    @Test
    fun `做一张核验卡发给家人，图上写明依据和局限`() {
        share("poster.jpg").use {
            see("看完了")
            tap("发给家人")
            see("把这份文件发出去？")
            shot("18-card")
            tap("确认，去选应用")
            waitFor("打开分享面板") { generateSequence { shadowOf(app).nextStartedActivity }.any { it.action == Intent.ACTION_CHOOSER } }
        }
        assertTrue("没选处境就不存", runBlocking { desk.matters() }.isEmpty())
    }
}
