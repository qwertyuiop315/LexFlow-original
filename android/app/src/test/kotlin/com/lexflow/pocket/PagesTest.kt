package com.lexflow.pocket

import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.core.app.ActivityScenario
import com.lexflow.pocket.check.CheckActivity
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.MatterEvent
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** 其余页面，以及深色、小屏和大字号下的样子。 */
class PagesTest : ScreenTest() {
    @Test
    fun `没有记录时说明从哪里开始，查法条、看案例和隐私页都离线可用`() {
        ActivityScenario.launch(MainActivity::class.java).use {
            see("在别的应用里看到，不用先回来")
            shot("30-first-time")
            press("查法条和案例")
            see("真实案例")
            shot("31-laws")
            compose.onNode(hasSetTextAction()).performTextInput("别人用我的脸做视频")
            see("第一千零一十九条")
            shot("32-law-search")
            compose.onAllNodesWithText("第一千零一十九条", substring = true).onFirst().performClick()
            see("去官网核对")
            shot("33-article")
            press("返回")
            press("返回")
            press("隐私与授权")
            see("你的内容只在这台手机上")
            shot("34-trust")
            reach("关于 LexFlow")
            shot("35-trust-more")
            tap("关于 LexFlow")
            see("先看依据，再决定怎么办")
            shot("36-about")
            press("返回")
            tap("试用反馈")
            see("我愿意经常用它")
            shot("37-feedback")
            press("返回")
            reach("对外账本")
            tap("对外账本")
            see("还没有任何内容离开过这台手机")
        }
    }

    @Test
    fun `手边没有可疑的内容，也能拿自带的例子试一试`() {
        ActivityScenario.launch(MainActivity::class.java).use { tap("一条催转账的消息") }
        ActivityScenario.launch<CheckActivity>(checkNotNull(shadowOf(app).nextStartedActivity)).use {
            see("看完了")
            see("先停一停，别转钱、别给验证码")
        }
    }

    @Test
    fun `应用放错格子的材料可以拿出来，材料还在`() {
        val shot = Evidence("e1", "和小林的聊天", EvidenceKind.SCREENSHOT, "从微信分享")
        val id = start(*LIKENESS, MatterEvent.EvidenceAdded(shot), MatterEvent.EvidencePlaced("e1", "used", "page"))
        openMatter(id).use {
            tap("材料")
            reach("内容里用了你的脸或声音")
            tap("内容里用了你的脸或声音")
            press("从这一格拿出来")
            waitFor("从格子里拿出来") { matter(id).placements.isEmpty() }
        }
        assertEquals("和小林的聊天", matter(id).evidence.single().title)
    }

    @Test
    @Config(qualifiers = "+night")
    fun `深色模式`() = walk("dark")

    @Test
    @Config(qualifiers = "w320dp-h640dp-xhdpi")
    fun `小屏手机也放得下`() = walk("small")

    @Test
    fun `字号调大三成也放得下`() {
        RuntimeEnvironment.setFontScale(1.3f)
        walk("large")
    }

    private fun walk(look: String) {
        share("poster.jpg").use {
            see("看完了")
            shot("40-checked-$look")
            tap("看看该怎么办")
            tap("我的脸或声音被 AI 用了")
            waitFor("记下了") { runBlocking { desk.matters() }.isNotEmpty() }
        }
        val id = runBlocking { desk.matters().single() }.id
        ActivityScenario.launch(MainActivity::class.java).use {
            see("这是 AI 做的吗？")
            scrollTo("在办的事")
            shot("41-home-$look")
        }
        openMatter(id).use {
            see("你的脸或声音被拿去做什么了？")
            shot("42-matter-$look")
            scrollTo("材料")
            tap("材料")
            see("证据拼图")
            shot("43-materials-$look")
        }
    }
}
