package com.lexflow.zuoshu

import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performTextReplacement
import com.lexflow.zuoshu.knowledge.EvidenceKind
import com.lexflow.zuoshu.matter.Evidence
import com.lexflow.zuoshu.matter.MatterEvent
import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.robolectric.annotation.Config

/** 提醒过没回音，发一份书面通知。 */
@Config(shadows = [PdfPages::class])
class NoticeTest : ScreenTest() {
    @Test
    fun `合同里写着的地址先填上，核对改过以后写进通知，也记在这件事上`() {
        app.clock.now = LocalDateTime.of(2026, 12, 20, 9, 0)
        val lease = Evidence("e1", "租赁合同", EvidenceKind.SCREENSHOT, "用户选择", text = "一、房屋坐落：示例市示例区示例路 1 号 2 单元 301 室。\n二、租赁期限：自 2025 年 12 月 1 日起")
        val id =
            start(
                *DEPOSIT,
                MatterEvent.PursuitStarted,
                MatterEvent.EvidenceAdded(lease),
                MatterEvent.EvidencePlaced("e1", "relation", "lease"),
                MatterEvent.ActionTaken("remind", LocalDate.of(2026, 12, 5), "微信", waitUntil = LocalDate.of(2026, 12, 8)),
            )
        openMatter(id).use {
            see("有哪些办法")
            scrollTo("看全部")
            tap("看全部 10 个办法")
            scrollTo("发一份书面通知")
            tap("发一份书面通知，写明最后日期")
            tap("写好给我看")
            see("从「租赁合同」里认出来的，请核对")
            shot("20-notice")
            compose.onNode(hasSetTextAction() and hasText("房屋地址")).performTextReplacement("示例市示例区示例路 1 号 2 单元 302 室")
            see("2单元302室")
            tap("存成 PDF")
            see("把这份文件发出去？")
            shot("21-notice-confirm")
            tap("确认，去选应用")
            see("发出去了吗？")
            tap("记下来")
            see("等房东李姐回复")
        }
        val matter = matter(id)
        assertEquals("示例市示例区示例路 1 号 2 单元 302 室", matter.place)
        assertTrue(matter.drafts.single().text, "302室" in matter.drafts.single().text)
        val pdf = checkNotNull(app.cacheDir.resolve("shared").walk().firstOrNull { it.extension == "pdf" })
        assertEquals("%PDF", pdf.readBytes().decodeToString(0, 4))
    }
}
