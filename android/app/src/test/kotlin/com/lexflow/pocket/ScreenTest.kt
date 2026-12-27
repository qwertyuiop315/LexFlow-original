package com.lexflow.pocket

import android.content.ClipData
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Looper
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.ComposeTimeoutException
import androidx.compose.ui.test.SemanticsMatcher.Companion.keyIsDefined
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.test.core.app.ActivityScenario
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.RoborazziOptions
import com.github.takahirom.roborazzi.RoborazziTaskType
import com.github.takahirom.roborazzi.captureScreenRoboImage
import com.lexflow.pocket.capture.CaptureActivity
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Promise
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Speaker
import java.io.File
import java.time.Duration
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf

/** 界面测试共用的动作。识别、判断和法规库都是真的，只有数据库在内存里、时间可以拨。 */
@RunWith(RobolectricTestRunner::class)
abstract class ScreenTest {
    @get:Rule
    val compose = createEmptyComposeRule()

    protected val app = RuntimeEnvironment.getApplication() as TestApp
    protected val desk get() = app.graph.desk

    /** 界面图存到 build/shots，供人检查和写进文档；顺便量一遍，图上的字都要看得清。 */
    protected fun shot(name: String) {
        // 弹层后面的内容本来就压暗了，只量最上面那一层。
        val top = compose.onAllNodes(isRoot(), useUnmergedTree = true).fetchSemanticsNodes().last()
        val texts = compose.onAllNodes(keyIsDefined(SemanticsProperties.Text), useUnmergedTree = true).fetchSemanticsNodes().filter { node -> generateSequence(node) { it.parent }.last().id == top.id }
        assertEquals("$name 上有看不清的字", emptyList<String>(), Legibility.unreadable(BitmapFactory.decodeFile(capture(name).path), texts))
    }

    @OptIn(ExperimentalRoborazziApi::class)
    private fun capture(name: String) = File("build/shots/$name.png").also { captureScreenRoboImage(it, RoborazziOptions(RoborazziTaskType.Record)) }

    protected fun see(text: String, seconds: Long = 60) = waitFor("等「$text」出现", seconds) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }

    protected fun tap(text: String) {
        see(text)
        compose.onAllNodesWithText(text).onFirst().performClick()
    }

    /** 点图标按钮。 */
    protected fun press(description: String) {
        waitFor("等「$description」按钮出现") { compose.onAllNodesWithContentDescription(description).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithContentDescription(description).performClick()
    }

    /** 在长列表里往下找，没显示过的也能找到。 */
    protected fun scrollTo(text: String) = compose.onNode(hasScrollToNodeAction()).performScrollToNode(hasText(text, substring = true))

    /** 把普通页面滚到这一处。 */
    protected fun reach(text: String) = compose.onAllNodesWithText(text).onFirst().performScrollTo()

    /** 像从微信分享进来那样打开留底页。 */
    protected fun share(picture: String, matter: String? = null): ActivityScenario<CaptureActivity> {
        val uri = Uri.parse("content://chat.test/$picture.png")
        shadowOf(app.contentResolver).registerInputStreamSupplier(uri) { checkNotNull(javaClass.getResourceAsStream("/journey/$picture.png")) }
        val intent =
            Intent(app, CaptureActivity::class.java)
                .setAction(Intent.ACTION_SEND)
                .setType("image/png")
                .putExtra(Intent.EXTRA_STREAM, uri)
                .putExtra("matter", matter)
        intent.clipData = ClipData.newRawUri(null, uri)
        return ActivityScenario.launch(intent)
    }

    protected fun openMatter(id: String): ActivityScenario<MainActivity> = ActivityScenario.launch(MainActivity.open(app, id))

    protected fun start(vararg events: MatterEvent): String = runBlocking { desk.open(events.toList()) }

    protected fun matter(id: String): Matter = runBlocking { checkNotNull(app.graph.store.get(id)) }

    /**
     * 等条件成立。测试里系统时钟不会自己走，每看一次就往前推一帧，防抖、写存档这些事才会继续。
     *
     * 一直没等到就把当时的屏幕存下来，看图比看报错快。
     */
    protected fun waitFor(what: String, seconds: Long = 60, condition: () -> Boolean) =
        try {
            compose.waitUntil(what, seconds * 1000) {
                shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
                condition()
            }
        } catch (stuck: ComposeTimeoutException) {
            capture("stuck-${javaClass.simpleName}")
            throw stuck
        }

    protected companion object {
        val DEPOSIT =
            arrayOf(
                MatterEvent.Opened("押金", "房东李姐", "rent-deposit"),
                MatterEvent.PromiseRecorded(
                    Promise(
                        id = "p1",
                        by = Speaker.OTHER,
                        what = "退押金",
                        amount = Money.yuan(2800),
                        due = LocalDate.of(2026, 12, 4),
                        quote = "没什么问题的话，周五前把2800押金退给你",
                        saidAt = LocalDateTime.of(2026, 12, 1, 20, 8),
                    ),
                ),
            )
    }
}
