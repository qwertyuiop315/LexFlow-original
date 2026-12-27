package com.lexflow.pocket

import android.net.TrafficStats
import android.os.Process
import androidx.test.uiautomator.Condition
import androidx.test.uiautomator.UiDevice
import com.lexflow.pocket.matter.Outcome
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.SpeechAct
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 从聊天应用走到钱到账，中间经过系统分享面板、通知栏和发送消息的应用。 */
class FlowOnPhoneTest : PhoneTest() {
    private fun matter() = runBlocking { app.graph.desk.matters().single() }

    @Test
    fun 一笔押金从聊天里走到钱到账() {
        val before = transferred()

        // 12 月 1 日晚，房东在聊天里答应周五前退。
        at(1, 20, 15)
        shareFromChat("deposit-promise")
        see("有个前提")
        tap("记下来，12 月 4 日（周五）提醒我")
        see("记下了")
        tap("回到聊天")
        see("分享截图")

        // 过了说好的日子，通知来问，在通知上直接回答。
        at(5, 9, 30)
        runBlocking { app.graph.reminders.fire() }
        answerNotification("房东李姐答应", "还没有")
        see("有哪些办法")
        tap("看看怎么说")
        tap("写好给我看")
        see("都核对过了")
        tap("核对后发送")
        see("就这样发出去？")
        tap("确认，去选应用")

        // 发给谁、发不发由用户在系统面板里定，这里看一眼就返回。
        assertTrue("应该离开 LexFlow，到系统的分享面板", device.wait(Condition<UiDevice, Boolean> { SHARE_SHEET.matches(it.currentPackageName.orEmpty()) }, PATIENCE))
        device.pressBack()
        see("发出去了吗？")
        tap("记下来")
        see("等房东李姐回复")

        // 第二天对方改口要扣钱，办法跟着变。
        at(6, 10, 32)
        shareFromChat("deposit-reply")
        see("的后续")
        tap("记下来，看看怎么应对")
        see("因为这次的新情况")
        see("推荐的办法从「先提醒一次」换成「让对方把扣的钱一笔一笔说清楚」")
        tap("看看怎么办")
        see("有哪些办法")
        assertEquals(SpeechAct.PARTIAL, matter().replies.last().act)

        // 三天后钱到账，了结。
        at(9, 12, 0)
        press("更多")
        tap("已经兑现了")
        tap("都收到了")
        see("已兑现")
        val matter = matter()
        assertEquals(Outcome.KEPT to Money.ZERO, matter.outcome?.outcome to matter.outstanding)
        assertNull("记录要一条接一条对得上", runBlocking { app.graph.store.firstBroken(matter.id) })
        assertTrue("存下的原图要原样取得出来", matter.evidence.isNotEmpty() && matter.evidence.mapNotNull { it.sha256 }.all(app.graph.files::intact))

        val traffic = before?.let { checkNotNull(transferred()) - it }
        report("flow-traffic.txt").writeText(if (traffic == null) "这个系统不提供统计" else "$traffic 字节")
        assertTrue("从留底到了结都不用联网，却收发了 $traffic 字节", traffic == null || traffic == 0L)
    }

    /** 系统记下的本应用收发字节数，不经过应用自己的账本。有的系统不提供，返回空。 */
    private fun transferred(): Long? =
        listOf(TrafficStats.getUidTxBytes(Process.myUid()), TrafficStats.getUidRxBytes(Process.myUid())).takeIf { TrafficStats.UNSUPPORTED.toLong() !in it }?.sum()

    private companion object {
        /** 系统分享面板所在的包，安卓 14 起独立成一个应用。 */
        val SHARE_SHEET = Regex("""android|.*\.intentresolver""")
    }
}
