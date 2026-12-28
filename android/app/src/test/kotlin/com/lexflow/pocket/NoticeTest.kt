package com.lexflow.pocket

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.text.AnnotatedString
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Verdict
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.robolectric.annotation.Config

/** 对方不回，给平台写一份正式的侵权通知。 */
@Config(shadows = [PdfPages::class])
class NoticeTest : ScreenTest() {
    @Test
    fun `缺的事实当场补，写进通知，鉴别情况连同局限一起写上`() {
        val poster = app.graph.files.save(File("src/test/resources/journey/poster.jpg").readBytes())
        val card = EvidenceCard("label", Basis.MARK, "文件里写着「属于」AI 生成合成内容。", "能说明制作方自己标明了这是 AI 做的。", "标识可以被别人改写。")
        val inspection = Inspection(Media.IMAGE, Arrival.PICKED, Verdict.DECLARED, listOf(card), engine = listOf("GB 45438-2025 附录 E"), at = Instant.EPOCH, millis = 900)
        val seen = Evidence("e1", "手机里的图片", EvidenceKind.PHOTO, "从手机里选的", Arrival.PICKED, sha256 = poster, file = poster, inspection = inspection)
        val id =
            start(
                *LIKENESS,
                MatterEvent.EvidenceAdded(seen),
                MatterEvent.FactNoted("link", "https://video.example.com/v/10086"),
                MatterEvent.QuestionAnswered("kind", "ad"),
                MatterEvent.ActionTaken("contact", LocalDate.of(2026, 12, 1), "微信", waitUntil = LocalDate.of(2026, 12, 4), direct = true),
            )
        app.clock.now = LocalDateTime.of(2026, 12, 5, 9, 0)
        openMatter(id).use {
            tap("办法")
            scrollTo("通知平台删除")
            tap("通知平台删除")
            tap("写好给我看")
            see("先填这几项，稿子会更准")
            shot("20-notice")
            tap("在哪个平台")
            compose.onNode(hasSetTextAction() and hasAnyAncestor(isDialog())).performSemanticsAction(SemanticsActions.SetText) { it(AnnotatedString("示例视频平台")) }
            tap("记下来")
            see("平台：示例视频平台")
            tap("发布者的账号")
            see("先填了你说过的对方，不对就改。")
            tap("记下来")
            see("发布账号：示例鲜果旗舰店")
            // 自己改过的稿子，换要求之前先问，不悄悄冲掉。
            compose.onNodeWithContentDescription("稿子，可以直接改").performSemanticsAction(SemanticsActions.InsertTextAtCursor) { it(AnnotatedString("请尽快处理。")) }
            reach("在发布内容的账号上公开道歉，消除影响")
            tap("在发布内容的账号上公开道歉，消除影响")
            see("你在稿子里改过的地方会丢掉。")
            tap("留着")
            see("请尽快处理。")
            tap("存成 PDF")
            see("把这份文件发出去？")
            shot("21-notice-confirm")
            tap("确认，去选应用")
            see("发出去了吗？")
            tap("记下来")
            waitFor("记下已经通知平台") { matter(id).pending?.option == "platform" }
        }
        val text = matter(id).drafts.single().text
        listOf("https://video.example.com/v/10086", "示例视频平台", "示例鲜果旗舰店", "第一千一百九十五条").forEach { assertTrue("$it 应该写进通知：\n$text", it in text) }
        val pdf = checkNotNull(app.cacheDir.resolve("shared").walk().firstOrNull { it.extension == "pdf" })
        assertEquals("%PDF", pdf.readBytes().decodeToString(0, 4))
    }
}
