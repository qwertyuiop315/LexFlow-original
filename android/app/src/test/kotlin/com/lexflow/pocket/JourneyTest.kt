package com.lexflow.pocket

import com.lexflow.pocket.model.Verdict
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test

/** 从刷到一张用了自己脸的海报，到对方删掉，完整走一遍。 */
class JourneyTest : ScreenTest() {
    private fun matter() = runBlocking { desk.matters().single() }

    @Test
    fun `脸被拿去卖货，从看依据到对方删掉`() {
        // 海报分享进来。画面模型没看出痕迹，文件里的国标标识能当场查实。
        share("poster.jpg").use {
            see("看完了")
            see("自己写明是 AI 做的")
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

        openMatter(id).use {
            see("你的脸或声音被拿去做什么了？")
            shot("04-first-question")
            tap("拿去卖东西、打广告")
            see("这个结果在这件事里管什么用")
            shot("05-analysis")
            tap("办法")
            see("现在推荐")
            shot("06-ways")
        }
    }
}
