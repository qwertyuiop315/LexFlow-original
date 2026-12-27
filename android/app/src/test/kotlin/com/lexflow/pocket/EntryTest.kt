package com.lexflow.pocket

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import androidx.core.content.ContextCompat
import androidx.test.core.app.ActivityScenario
import com.lexflow.pocket.capture.CaptureActivity
import com.lexflow.pocket.entry.ReminderActions
import com.lexflow.pocket.matter.Outcome
import java.io.ByteArrayOutputStream
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.robolectric.Shadows.shadowOf

/** 从系统各处进来：到期通知、选中文字、聊天记录压缩包。 */
class EntryTest : ScreenTest() {
    private val notifications get() = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications

    private val Notification.title get() = extras.getCharSequence(Notification.EXTRA_TITLE).toString()

    @Before
    fun allow() {
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        // 测试环境不会按清单登记没有过滤条件的接收器，手动登记一次。
        ContextCompat.registerReceiver(app, ReminderActions(), IntentFilter(ReminderActions.KEPT), ContextCompat.RECEIVER_NOT_EXPORTED)
    }

    @Test
    fun `到了说好的日子弹一条通知，锁屏上不露内容，直接在通知上就能了结`() {
        val id = start(*DEPOSIT)
        app.clock.now = LocalDateTime.of(2026, 12, 4, 9, 59)
        assertTrue("还没到点不打扰", runBlocking { app.graph.reminders.fire() }.isEmpty())

        app.clock.now = LocalDateTime.of(2026, 12, 4, 10, 1)
        runBlocking { app.graph.reminders.fire() }
        val notice = notifications.single()
        assertTrue(notice.title, "房东李姐" in notice.title || "2800" in notice.title)
        assertFalse("锁屏上看不到是谁、多少钱", "李姐" in notice.publicVersion.title || "2800" in notice.publicVersion.title)
        assertEquals(listOf("已兑现", "还没有", "明天再问"), notice.actions.map { it.title.toString() })
        assertTrue("同一条只弹一次", runBlocking { app.graph.reminders.fire() }.isEmpty())

        notice.actions.first().actionIntent.send()
        waitFor("记成已兑现") { matter(id).outcome?.outcome == Outcome.KEPT }
    }

    @Test
    fun `全部删除以后，记录没了，已经弹出来的通知也撤掉`() {
        start(*DEPOSIT)
        app.clock.now = LocalDateTime.of(2026, 12, 4, 10, 1)
        runBlocking { app.graph.reminders.fire() }
        assertEquals(1, notifications.size)
        ActivityScenario.launch(MainActivity::class.java).use {
            see("兑现了吗")
            press("隐私与授权")
            see("你的内容只在这台手机上")
            reach("删除手机上的全部内容")
            tap("删除手机上的全部内容")
            see("找不回来")
            tap("全部删除")
            see("别人答应你的事，在这里等着兑现")
        }
        assertTrue(runBlocking { desk.matters() }.isEmpty())
        assertTrue(notifications.isEmpty())
        assertEquals("数据钥匙也换掉", 1, app.keys.renewed)
        start(*DEPOSIT)
        assertEquals("换了钥匙照样能用", 1, runBlocking { desk.matters() }.size)
    }

    @Test
    fun `在聊天里选中一句话，也能直接留底`() {
        val intent = Intent(app, CaptureActivity::class.java).setAction(Intent.ACTION_PROCESS_TEXT).setType("text/plain").putExtra(Intent.EXTRA_PROCESS_TEXT, "这个月15号之前把1860工资打给你")
        ActivityScenario.launch<CaptureActivity>(intent).use {
            see("说了时间")
            shot("28-selected-text")
        }
    }

    @Test
    fun `聊天记录压缩包先问哪个是自己，选过一次就记住`() {
        val record = "陈同学 2026-12-01 18:31\n王经理，我十一月兼职的工资还没发，一共1860\n\n王经理 2026-12-01 18:35\n这个月15号之前把1860打给你\n"
        val archive = ByteArrayOutputStream().also { out -> ZipOutputStream(out).use { zip -> zip.putNextEntry(ZipEntry("聊天记录/聊天记录.txt")); zip.write(record.toByteArray()) } }.toByteArray()
        val uri = Uri.parse("content://chat.test/record.zip")
        shadowOf(app.contentResolver).registerInputStreamSupplier(uri) { archive.inputStream() }
        val intent = Intent(app, CaptureActivity::class.java).setAction(Intent.ACTION_SEND).setType("application/zip").putExtra(Intent.EXTRA_STREAM, uri)
        ActivityScenario.launch<CaptureActivity>(intent).use {
            see("聊天里哪个是你？")
            shot("29-who-am-i")
            tap("陈同学")
            tap("记下来，12 月 15 日提醒我")
            see("记下了")
        }
        val saved = runBlocking { desk.matters().single() }
        assertEquals(listOf("王经理", "wage", LocalDate.of(2026, 12, 15)), listOf(saved.counterpart, saved.playbook, saved.due))
        assertEquals(setOf("陈同学"), runBlocking { app.graph.settings.current().myNames })
    }
}
