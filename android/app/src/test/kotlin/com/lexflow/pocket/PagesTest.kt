package com.lexflow.pocket

import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.performTextInput
import androidx.test.core.app.ActivityScenario
import com.lexflow.pocket.matter.MatterEvent
import java.time.LocalDateTime
import org.junit.Test
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** 其余页面，以及深色和大字号下的样子。 */
class PagesTest : ScreenTest() {
    @Test
    fun `没有记录时说明从哪里开始，查法条和隐私页都离线可用`() {
        ActivityScenario.launch(MainActivity::class.java).use {
            see("别人答应你的事，在这里等着兑现")
            shot("30-first-time")
            press("查法条")
            see("随身带着")
            compose.onNode(hasSetTextAction()).performTextInput("房东不退押金怎么办")
            see("《住房租赁条例》第十条")
            shot("31-law-search")
            tap("《住房租赁条例》第十条")
            see("去官网核对")
            shot("32-article")
            press("返回")
            press("返回")
            press("隐私与授权")
            see("你的内容只在这台手机上")
            shot("33-trust")
            reach("关于 LexFlow")
            shot("34-trust-more")
            tap("关于 LexFlow")
            see("先看清真假，再决定怎么办")
            shot("35-about")
            reach("测一下")
            tap("测一下")
            // 要反复读图，电脑忙的时候会慢一些。
            see("毫秒，最慢", seconds = 240)
            press("返回")
            tap("试用反馈")
            see("我愿意经常用它")
            shot("36-feedback")
            press("返回")
            reach("对外账本")
            tap("对外账本")
            see("还没有任何内容离开过这台手机")
        }
    }

    @Test
    @Config(qualifiers = "+night")
    fun `深色模式`() = walk("dark")

    @Test
    @Config(qualifiers = "w320dp-h640dp")
    fun `小屏手机也放得下`() = walk("small")

    @Test
    fun `字号调大三成也放得下`() {
        RuntimeEnvironment.setFontScale(1.3f)
        walk("large")
    }

    private fun walk(look: String) {
        app.clock.now = LocalDateTime.of(2026, 12, 5, 9, 30)
        val id = start(*DEPOSIT, MatterEvent.PursuitStarted)
        ActivityScenario.launch(MainActivity::class.java).use {
            see("要处理")
            shot("40-home-$look")
        }
        openMatter(id).use {
            see("看看怎么说")
            shot("41-matter-$look")
            scrollTo("经过")
            shot("42-puzzle-$look")
        }
        share("deposit-reply").use {
            see("的后续")
            shot("43-follow-$look")
        }
    }
}
