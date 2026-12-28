package com.lexflow.pocket

import android.content.Intent
import android.net.Uri
import android.os.SystemClock
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Condition
import androidx.test.uiautomator.UiDevice
import com.lexflow.pocket.model.Verdict
import java.util.regex.Pattern
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * 和真的工作台对着走一遍：扫码、比数字、传原文件、等复核、收意见、两边删干净。
 *
 * 电脑那一侧由 frontend/e2e/phone-handoff.spec.ts 操作，也由它启动这里，二维码的内容从参数 `pairing` 传进来。
 */
class HandoffOnPhoneTest : PhoneTest() {
    private fun matter() = runBlocking { app.graph.desk.matters().single() }

    private fun ticket() = runBlocking { app.graph.handoff.ticket(matter().id) }

    private fun until(what: String, millis: Long = PATIENCE, met: () -> Boolean) = assertTrue(what, device.wait(Condition<UiDevice, Boolean> { met() }, millis))

    @Test
    fun 连同原文件交给工作台_意见回到手机_两边都删掉() {
        val pairing = InstrumentationRegistry.getArguments().getString("pairing")
        assumeTrue("要和工作台一起跑", pairing != null)

        shareFromChat("poster.jpg")
        see("看完了")
        tap("看看该怎么办")
        tap("我的脸或声音被 AI 用了")
        see("你的脸或声音被拿去做什么了？")
        val phoneVerdict = matter().finding?.verdict

        // 用系统相机扫码，系统认得出是 LexFlow 的链接，直接打开应用。
        app.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(pairing)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        see("要交哪件事？")
        tap(matter().title)
        see("想请对方看什么？")
        scrollTo(matter().evidence.single().title).click()
        scrollTo("先看看会发出什么").click()
        see("把这些内容交给工作台？")
        tap("确认，加密发送")

        see("电脑上显示的是这四位数吗？")
        val digits = checkNotNull(device.findObject(By.text(FOUR_DIGITS))).text.filter(Char::isDigit)
        assertEquals("屏幕上的数字就是算出来的核对码", checkNotNull(ticket()).checkCode, digits)
        device.takeScreenshot(report("handoff-1-code.png"))
        report("handoff-code.txt").writeText(digits)
        tap("一样")
        until("原文件一直没传完", DESK) { ticket()?.unsent?.isEmpty() == true }

        // 等电脑那边复核完、把意见发回来。
        until("一直没有收到意见", DESK) { matter().advice.isNotEmpty() }
        see("工作台的意见")
        SystemClock.sleep(1_000)
        device.takeScreenshot(report("handoff-2-advice.png"))
        val review = matter().finding?.review
        assertEquals(Verdict.DECLARED, phoneVerdict)
        assertNotNull("复核结果要记在这份材料上", review)
        report("handoff-review.txt").writeText("手机初查：${phoneVerdict?.label}；工作台复核：${review?.verdict?.label}")

        scrollTo("不用再看了，删掉中转的内容").click()
        until("手机上的钥匙和存根没有删掉") { ticket() == null }
    }

    private companion object {
        /** 电脑那边要跑模型、写意见，给足时间。 */
        const val DESK = 600_000L
        val FOUR_DIGITS: Pattern = Pattern.compile("""\d( \d){3}""")
    }
}
