package com.lexflow.pocket

import android.Manifest
import android.content.Context
import android.os.Build
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.BySelector
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import java.io.File
import java.time.LocalDateTime
import java.util.regex.Pattern
import kotlinx.coroutines.runBlocking
import org.junit.Before
import org.junit.Rule
import org.junit.rules.TestWatcher
import org.junit.runner.Description
import org.junit.runner.RunWith

/**
 * 在真手机或模拟器上跑的测试。
 *
 * 点击经过系统，看得到什么才能点什么，和人用的路径一样。
 * 加参数 `pause` 可以让每一步停几毫秒，录演示视频时看得清。
 */
@RunWith(AndroidJUnit4::class)
abstract class PhoneTest {
    protected val app: PhoneApp = ApplicationProvider.getApplicationContext()
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    protected val device: UiDevice = UiDevice.getInstance(instrumentation)
    private val pause = InstrumentationRegistry.getArguments().getString("pause")?.toLong() ?: 0

    /** 没走通时留下当时的屏幕，看图比看报错快。 */
    @get:Rule
    val evidence =
        object : TestWatcher() {
            override fun failed(e: Throwable, description: Description) {
                device.takeScreenshot(report("failed-${description.methodName}.png"))
                device.dumpWindowHierarchy(report("failed-${description.methodName}.xml"))
            }
        }

    @Before
    fun startClean() {
        val needed = listOfNotNull(Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS.takeIf { Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU })
        needed.forEach { instrumentation.uiAutomation.grantRuntimePermission(app.packageName, it) }
        runBlocking { app.graph.eraseEverything() }
        device.wakeUp()
        device.executeShellCommand("wm dismiss-keyguard")
        device.pressHome()
    }

    /** 把时钟拨到 2026 年 12 月的某一刻。 */
    protected fun at(day: Int, hour: Int, minute: Int) {
        app.clock.now = LocalDateTime.of(2026, 12, day, hour, minute)
        runBlocking { app.graph.desk.refreshDay() }
    }

    /** 打开聊天应用替身里的一张图片，点它的分享，在系统面板里选「看看是不是 AI」。 */
    protected fun shareFromChat(picture: String) {
        openChat(picture)
        tap("分享图片")
        pick(app.getString(R.string.check_label))
    }

    protected fun openChat(picture: String) {
        val chat = "${instrumentation.context.packageName}/com.lexflow.pocket.stand.ChatActivity"
        val answer = device.executeShellCommand("am start -W -n $chat --es picture $picture --activity-clear-task")
        check("Status: ok" in answer) { "聊天应用替身没有打开：$answer" }
    }

    /** 等到屏幕上出现含有 [text] 的字。 */
    protected fun see(text: String): UiObject2 = find(By.textContains(text), text)

    /** 点写着 [text] 的按钮，要一字不差。 */
    protected fun tap(text: String) = find(By.text(text), text).click()

    /** 往下翻，直到出现含有 [text] 的字。 */
    protected fun scrollTo(text: String): UiObject2 {
        repeat(SWIPES) {
            device.wait(Until.findObject(By.textContains(text)), GLANCE)?.let { found ->
                SystemClock.sleep(pause)
                return found
            }
            device.swipe(device.displayWidth / 2, device.displayHeight * 3 / 4, device.displayWidth / 2, device.displayHeight * 2 / 5, SLOWLY)
        }
        return see(text)
    }

    /** 点图标按钮。 */
    protected fun press(description: String) = find(By.desc(description), description).click()

    /** 拉下通知栏，在标题含有 [title] 的那条通知上点 [button]。通知收着的时候看不到按钮，先展开。 */
    protected fun answerNotification(title: String, button: String) {
        val row = pullDown(title)
        if (device.wait(Until.findObject(By.text(button)), MOMENT) == null) {
            generateSequence(row) { it.parent }.firstNotNullOf { it.findObject(By.res("android:id/expand_button")) }.click()
        }
        tap(button)
    }

    /** 通知正往外弹的时候去拉通知栏，安卓 8 有时只画出一半。收起来再拉，人也会这么做。 */
    private fun pullDown(title: String): UiObject2 {
        repeat(PULLS) {
            device.openNotification()
            device.wait(Until.findObject(By.textContains(title)), MOMENT)?.let { return it }
            device.pressBack()
            device.waitForIdle()
        }
        error("通知栏里没有「$title」。屏幕上有：${onScreen()}")
    }

    /** 系统分享面板一次只显示几个应用，没看到就往上拉。 */
    private fun pick(label: String) {
        repeat(SWIPES) {
            device.wait(Until.findObject(By.text(label)), MOMENT)?.let { found ->
                SystemClock.sleep(pause)
                return found.click()
            }
            device.swipe(device.displayWidth / 2, device.displayHeight * 3 / 4, device.displayWidth / 2, device.displayHeight / 4, SLOWLY)
        }
        error("系统分享面板里没有「$label」")
    }

    private fun find(selector: BySelector, what: String): UiObject2 =
        checkNotNull(device.wait(Until.findObject(selector), PATIENCE)) { "等了一分钟，没看到「$what」。屏幕上有：${onScreen()}" }.also { SystemClock.sleep(pause) }

    private fun onScreen(): String = device.findObjects(By.text(ANYTHING)).mapNotNull { it.text }.joinToString(" / ")

    protected companion object {
        const val PATIENCE = 60_000L
        private const val MOMENT = 5_000L
        private const val GLANCE = 1_000L
        private const val SWIPES = 8
        private const val PULLS = 4
        private const val SLOWLY = 30
        private val ANYTHING = Pattern.compile("(?s).+")

        /** 报告文件的位置。用 Gradle 跑时会自动拷回电脑的 build/outputs 目录。 */
        fun report(name: String): File {
            val folder = InstrumentationRegistry.getArguments().getString("additionalTestOutputDir")?.let(::File)
            return (folder ?: checkNotNull(ApplicationProvider.getApplicationContext<Context>().getExternalFilesDir("report"))).apply { mkdirs() }.resolve(name)
        }
    }
}
