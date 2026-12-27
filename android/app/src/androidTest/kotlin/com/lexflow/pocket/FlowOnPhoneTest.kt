package com.lexflow.pocket

import android.net.TrafficStats
import android.os.Process
import android.os.SystemClock
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Condition
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import com.lexflow.pocket.matter.Outcome
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Verdict
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 从聊天应用里的一张海报走到事情解决，中间经过系统分享面板、通知栏和发送消息的应用。 */
class FlowOnPhoneTest : PhoneTest() {
    private fun matter() = runBlocking { app.graph.desk.matters().single() }

    @Test
    fun 脸被拿去卖货_从看依据到对方删掉() {
        val before = transferred()

        // 12 月 1 日晚，同学发来一张用自己的脸卖水果的海报。
        at(1, 20, 15)
        shareFromChat("poster.jpg")
        see("看完了")
        see(Verdict.DECLARED.label)
        tap("看看该怎么办")
        tap("我的脸或声音被 AI 用了")
        see("你的脸或声音被拿去做什么了？")
        assertEquals(Verdict.DECLARED, matter().finding?.verdict)

        // 看这个结果在这件事里管什么用，写一条消息要求删掉。
        tap("拿去卖东西、打广告")
        see("这个结果在这件事里管什么用")
        tap("办法")
        scrollTo("发消息要求对方删掉").click()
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
        see("等")
        val waiting = checkNotNull(matter().pending) { "没有记下已经发了" }

        // 等的日子到了，通知来问，在通知上直接回答。
        val due = checkNotNull(waiting.waitUntil)
        at(due.dayOfMonth, 10, 5)
        runBlocking { app.graph.reminders.fire() }
        answerNotification("一直没有回复", "已经解决了")
        assertTrue("点了「已经解决了」却没有了结", device.wait(Condition<UiDevice, Boolean> { matter().outcome?.outcome == Outcome.SOLVED }, PATIENCE))

        val matter = matter()
        assertNull("记录要一条接一条对得上", runBlocking { app.graph.store.firstBroken(matter.id) })
        assertTrue("存下的原件要原样取得出来", matter.evidence.isNotEmpty() && matter.evidence.mapNotNull { it.sha256 }.all(app.graph.files::intact))

        val traffic = before?.let { checkNotNull(transferred()) - it }
        report("flow-traffic.txt").writeText(if (traffic == null) "这个系统不提供统计" else "$traffic 字节")
        assertTrue("从送检到解决都不用联网，却收发了 $traffic 字节", traffic == null || traffic == 0L)
    }

    @Test
    fun 没法分享的画面_用快捷开关取样来看() {
        openChat("poster.jpg")
        see("分享图片")
        agreeToSample()
        // 同意以后应用自己退开，取几秒画面，再弹出结果。取到的是屏幕，不是原文件，结论里要写明。
        see("看完了")
        scrollTo(Arrival.SCREEN.label)
    }

    /**
     * 拉下快捷设置点「看看这个」，在系统的同意窗口里点确定。各个版本的说法不同，确定按钮的编号一直没变。
     *
     * 系统要等面板拉下来才去连快捷开关，没连上时点了没有反应，所以没弹出窗口就再来一次。
     */
    private fun agreeToSample() {
        val tile = "${app.packageName}/com.lexflow.pocket.entry.CheckTile"
        listOf("remove-tile", "add-tile").forEach { device.executeShellCommand("cmd statusbar $it $tile") }
        repeat(TRIES) {
            device.openQuickSettings()
            SystemClock.sleep(SETTLE)
            device.executeShellCommand("cmd statusbar click-tile $tile")
            device.wait(Until.findObject(By.res("android:id/button1")), PATIENCE / TRIES)?.let { return it.click() }
        }
        error("没有弹出系统的同意窗口")
    }

    /** 系统记下的本应用收发字节数，不经过应用自己的账本。有的系统不提供，返回空。 */
    private fun transferred(): Long? =
        listOf(TrafficStats.getUidTxBytes(Process.myUid()), TrafficStats.getUidRxBytes(Process.myUid())).takeIf { TrafficStats.UNSUPPORTED.toLong() !in it }?.sum()

    private companion object {
        const val TRIES = 4
        const val SETTLE = 2_000L

        /** 系统分享面板所在的包，安卓 14 起独立成一个应用。 */
        val SHARE_SHEET = Regex("""android|.*\.intentresolver""")
    }
}
