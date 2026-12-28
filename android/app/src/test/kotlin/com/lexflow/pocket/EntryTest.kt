package com.lexflow.pocket

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import android.content.Intent
import android.content.IntentFilter
import androidx.activity.compose.setContent
import androidx.core.content.ContextCompat
import androidx.test.core.app.ActivityScenario
import com.lexflow.pocket.check.CheckActivity
import com.lexflow.pocket.entry.ReminderActions
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Outcome
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.platform.inspect.Specimen
import com.lexflow.pocket.ui.PocketNavigation
import com.lexflow.pocket.ui.theme.PocketTheme
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.robolectric.Shadows.shadowOf

/** 从系统各处进来：到期通知、选中文字、只有链接的分享。 */
class EntryTest : ScreenTest() {
    private val notifications get() = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications

    private val Notification.title get() = extras.getCharSequence(Notification.EXTRA_TITLE).toString()

    /** 12 月 1 日给对方发过消息，说好等三天。 */
    private val asked = MatterEvent.ActionTaken("contact", LocalDate.of(2026, 12, 1), "微信", waitUntil = LocalDate.of(2026, 12, 4), direct = true)

    @Before
    fun allow() {
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        // 测试环境不会按清单登记没有过滤条件的接收器，手动登记一次。
        ContextCompat.registerReceiver(app, ReminderActions(), IntentFilter(ReminderActions.SOLVED), ContextCompat.RECEIVER_NOT_EXPORTED)
    }

    @Test
    fun `页面刚搭好的那一刻送到的去处不会丢，不停在首页`() {
        val id = start(*LIKENESS)
        val entry = MutableStateFlow<Entry?>(null)
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            scenario.onActivity {
                it.setContent {
                    PocketTheme { PocketNavigation(app, entry) }
                    entry.tryEmit(Entry.OpenMatter(id)) // 页面已经按「没有去处」搭好，副作用还没跑
                }
            }
            tap("经过")
        }
    }

    @Test
    fun `等到日子对方没回就弹一条通知，锁屏上不露内容，直接在通知上就能了结`() {
        val id = start(*LIKENESS, asked)
        app.clock.now = LocalDateTime.of(2026, 12, 4, 9, 59)
        assertTrue("还没到点不打扰", runBlocking { app.graph.reminders.fire() }.isEmpty())

        app.clock.now = LocalDateTime.of(2026, 12, 4, 10, 1)
        runBlocking { app.graph.reminders.fire() }
        val notice = notifications.single()
        assertEquals("示例鲜果旗舰店一直没有回复", notice.title)
        assertEquals("锁屏上看不到是谁、什么事", "有件事该看看了", notice.publicVersion.title)
        assertEquals(listOf("已经解决了", "过三天再说"), notice.actions.map { it.title.toString() })
        assertTrue("同一条只弹一次", runBlocking { app.graph.reminders.fire() }.isEmpty())

        notice.actions.first().actionIntent.send()
        waitFor("记成已经解决") { matter(id).outcome?.outcome == Outcome.SOLVED }
    }

    @Test
    fun `全部删除以后，记录没了，已经弹出来的通知也撤掉`() {
        start(*LIKENESS, asked)
        app.clock.now = LocalDateTime.of(2026, 12, 4, 10, 1)
        runBlocking { app.graph.reminders.fire() }
        assertEquals(1, notifications.size)
        ActivityScenario.launch(MainActivity::class.java).use {
            see("在办的事")
            press("隐私与授权")
            see("你的内容只在这台手机上")
            reach("删除手机上的全部内容")
            tap("删除手机上的全部内容")
            see("找不回来")
            tap("全部删除")
            see("在别的应用里看到，不用先回来")
        }
        assertTrue(runBlocking { desk.matters() }.isEmpty())
        assertTrue(notifications.isEmpty())
        assertEquals("数据钥匙也换掉", 1, app.keys.renewed)
        start(*LIKENESS)
        assertEquals("换了钥匙照样能用", 1, runBlocking { desk.matters() }.size)
    }

    @Test
    fun `选中一段文字就能送检，写着是 AI 做的当场认出来`() {
        select("本文由 AI 生成，仅供参考。苹果含有丰富的膳食纤维，每天吃一个，有助于肠道健康。").use {
            see("看完了")
            see("写明是 AI 生成")
            shot("28-selected-text")
        }
    }

    @Test
    fun `同一张海报，原文件写明是 AI 生成，只剩截图就写明不是原来的文件`() {
        share("poster.jpg").use {
            see("写明是 AI 生成")
        }
        share("Screenshot_20261201_201530.jpg").use {
            see("没看出 AI 痕迹")
            see("这不等于是真的")
            see("能拿到原文件的话，把原文件分享过来再看一次")
            shot("17-screenshot-of-poster")
        }
    }

    @Test
    fun `标识没查成时不说没看出，说没法判断，再写明哪一步没做成`() =
        runBlocking {
            suspend fun look(fails: Int?) = app.graph.inspector.inspect(Specimen.file(app.contentResolver, TestFiles.uri("poster.jpg", fails), Arrival.SHARED)).inspection
            assertEquals(Verdict.DECLARED, look(null).verdict)
            // 第一次读是算指纹，第二次读是查标识。
            val unread = look(fails = 2)
            assertEquals(Verdict.UNCLEAR, unread.verdict)
            assertTrue(unread.cards.any { "「查文件里的标识和凭证」这一步没做成" in it.observation })
        }

    @Test
    fun `别的应用送来的参数不对，也只是说没有收到内容`() {
        val broken = Intent(app, CheckActivity::class.java).setAction(Intent.ACTION_SEND).putExtra("into", arrayOf("只有一半"))
        ActivityScenario.launch<CheckActivity>(broken).use { see("没有收到能看的内容") }
    }

    @Test
    fun `只分享来一个链接时说明白没有看到内容，链接留着用`() {
        select("https://video.example.com/v/10086").use {
            see("这里只有一个链接，没有内容本身")
            shot("29-only-link")
            tap("看看该怎么办")
            tap("我的脸或声音被 AI 用了")
            waitFor("记下了") { runBlocking { desk.matters() }.isNotEmpty() }
        }
        assertEquals("https://video.example.com/v/10086", runBlocking { desk.matters().single() }.facts["link"])
    }
}
