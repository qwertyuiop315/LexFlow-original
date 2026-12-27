package com.lexflow.zuoshu

import com.lexflow.zuoshu.knowledge.StartPoint
import com.lexflow.zuoshu.matter.MatterEvent
import com.lexflow.zuoshu.matter.Promise
import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.Speaker
import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Test

/** 期限从哪天算起，聊天里看不出来的就问用户。 */
class DatesTest : ScreenTest() {
    @Test
    fun `没填签收日时只说要填什么，填了才算出退货截止到哪天`() {
        app.clock.now = LocalDateTime.of(2026, 12, 2, 9, 0)
        val promise = Promise("p1", Speaker.OTHER, "退款", Money.yuan(259), LocalDate.of(2026, 12, 4), saidAt = LocalDateTime.of(2026, 12, 1, 14, 6))
        val id = start(MatterEvent.Opened("退款", "店铺客服", "refund"), MatterEvent.PromiseRecorded(promise), MatterEvent.PursuitStarted)
        openMatter(id).use {
            see("店铺客服")
            scrollTo("填签收那天")
            see("要知道签收那天是几号，才算得出到哪天截止")
            shot("22-ask-date")
            tap("填签收那天")
            tap("就这天")
            waitFor("签收日存下") { matter(id).dates[StartPoint.RECEIVED_DATE] != null }
            scrollTo("七天无理由退货的期限")
            see("到 2026 年 12 月 9 日")
            shot("23-date-known")
        }
        assertEquals(LocalDate.of(2026, 12, 2), matter(id).dates[StartPoint.RECEIVED_DATE])
    }
}
