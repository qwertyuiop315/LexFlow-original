package com.lexflow.pocket

import com.lexflow.pocket.matter.MatterEvent
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Test

/** 期限从哪天算起，看不出来的就问用户。 */
class DatesTest : ScreenTest() {
    @Test
    fun `没填签收日时只说要填什么，填了才算出退货截止到哪天`() {
        app.clock.now = LocalDateTime.of(2026, 12, 2, 9, 0)
        val id = start(MatterEvent.Opened("专家推荐的保健品", counterpart = "示例养生馆"), MatterEvent.SituationChosen("goods", "专家推荐的保健品"), MatterEvent.QuestionAnswered("paid", "yes"))
        openMatter(id).use {
            tap("办法")
            scrollTo("才算得出到哪天截止")
            shot("22-ask-date")
            scrollTo("填「哪天签收的」")
            tap("填「哪天签收的」")
            tap("就这天")
            waitFor("签收日存下") { matter(id).facts["received_on"] != null }
            scrollTo("七天无理由退货")
            see("到 2026 年 12 月 9 日")
            shot("23-date-known")
        }
        assertEquals("2026-12-02", matter(id).facts["received_on"])
    }
}
