package com.lexflow.zuoshu

import android.content.Intent
import android.net.Uri
import androidx.test.core.app.ActivityScenario
import com.lexflow.zuoshu.handoff.Direction
import com.lexflow.zuoshu.handoff.Pairing
import com.lexflow.zuoshu.handoff.Sealed
import com.lexflow.zuoshu.handoff.SealedChannel
import com.lexflow.zuoshu.handoff.ServerAddress
import com.lexflow.zuoshu.knowledge.EvidenceKind
import com.lexflow.zuoshu.knowledge.Tone
import com.lexflow.zuoshu.matter.Draft
import com.lexflow.zuoshu.matter.Evidence
import com.lexflow.zuoshu.matter.ExternalAction
import com.lexflow.zuoshu.matter.MatterEvent
import com.lexflow.zuoshu.platform.net.HandoffTicket
import com.lexflow.zuoshu.privacy.AliasBook
import java.time.LocalDateTime
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 扫电脑上的码，把一件事脱敏加密交给帮手，再把意见接回来。 */
class HelperTest : ScreenTest() {
    /** 电脑那一侧：真的解密，真的加密回意见。中转服务器也由它扮演。 */
    private class Desktop : Dispatcher() {
        val keys = SealedChannel.newKeyPair()
        lateinit var channel: SealedChannel
        var received = ""
        var deleted = false

        /** 帮手先点了结束，服务器上什么都没有了。 */
        var ended = false

        override fun dispatch(request: RecordedRequest): MockResponse =
            when (if (ended) "ENDED" else request.method) {
                "ENDED" -> MockResponse.Builder().code(404).body("""{"detail":"这次移交已经结束或过期"}""").build()
                "PUT" -> {
                    val body = Json.parseToJsonElement(request.body!!.utf8()).jsonObject
                    channel = SealedChannel.onDesktop(SESSION, keys, body.getValue("phone_key").jsonPrimitive.content)
                    received = channel.open(Direction.TO_DESKTOP, Json.decodeFromJsonElement(Sealed.serializer(), body.getValue("sealed"))).decodeToString()
                    MockResponse.Builder().body("""{"phone_token":"t1"}""").build()
                }
                "GET" -> MockResponse.Builder().body("""{"advice":[${Json.encodeToString(Sealed.serializer(), channel.seal(Direction.TO_PHONE, ADVICE.toByteArray()))}]}""").build()
                else -> MockResponse.Builder().code(204).build().also { deleted = true }
            }
    }

    private val desktop = Desktop()
    private val server = MockWebServer().apply { dispatcher = desktop; start() }

    @After
    fun close() = server.close()

    @Test
    fun `对方是谁不出手机，核对码两边一样，改好的稿子回来换成真名`() {
        app.clock.now = LocalDateTime.of(2026, 12, 6, 11, 0)
        val draft = Draft("d1", "ask-breakdown", "请对方说明扣款", Tone.GENTLE, "房东李姐您好，请说明每笔扣款。")
        val id = start(*DEPOSIT, MatterEvent.PursuitStarted, MatterEvent.DraftSaved(draft))
        val address = checkNotNull(ServerAddress.parse("http://127.0.0.1:${server.port}"))
        val code = Pairing(address, SESSION, SealedChannel.encode(desktop.keys.public), app.clock.instant().plusSeconds(300)).encode()

        // 用系统相机扫码也能进来，先问交哪件事。
        ActivityScenario.launch<MainActivity>(Intent(Intent.ACTION_VIEW, Uri.parse(code)).setClass(app, MainActivity::class.java)).use {
            see("要请人看哪件事？")
            tap("房东李姐 · 押金")
            see("带上哪些内容")
            shot("24-pack")
            tap("先看看会发出什么")
            see("把这些内容交给帮手？")
            see("【自然人_001】")
            shot("25-pack-confirm")
            tap("确认，加密发送")
            see("电脑上显示的是这四位数吗？")
            see(desktop.channel.checkCode.toList().joinToString(" "))
            shot("26-check-code")
            tap("一样")
            see("把扣款列清楚")
            shot("27-advice")
            reach("用这一版")
            tap("用这一版")
            waitFor("稿子换成改过的") { matter(id).drafts.any { it.editedByUser } }
            reach("不用再看了，删掉中转的内容")
            tap("不用再看了，删掉中转的内容")
            waitFor("服务器上的密文删掉") { desktop.deleted }
        }
        assertTrue(desktop.received, "【自然人_001】" in desktop.received && "2800" in desktop.received)
        assertFalse("真名不能离开手机", "李姐" in desktop.received)
        assertEquals("房东李姐您好，麻烦列一下每笔扣款的金额和单据。", matter(id).drafts.single().text)
        waitFor("手机上的钥匙和存根也删掉") { runBlocking { app.graph.handoff.ticket(id) } == null }
    }

    @Test
    fun `删掉一件事，交给帮手的那份也从服务器上删，别的事还在用的原图留着`() {
        val picture = app.graph.files.save("同一张截图".toByteArray())
        val evidence = MatterEvent.EvidenceAdded(Evidence("e1", "和房东李姐的聊天", EvidenceKind.SCREENSHOT, "从微信分享", sha256 = picture, file = picture))
        val own = app.graph.files.save("只有这件事用的收据".toByteArray())
        val receipt = MatterEvent.EvidenceAdded(Evidence("e2", "收据", EvidenceKind.PHOTO, "用户选择", sha256 = own, file = own))
        val id = start(*DEPOSIT, evidence, receipt)
        start(MatterEvent.Opened("水费", "房东李姐", "other"), evidence)
        handOver(id)
        openMatter(id).use {
            press("更多")
            tap("删除这件事")
            see("最晚三天后自动删除")
            shot("29-delete")
            tap("删除")
            see("水费")
        }
        assertTrue(desktop.deleted)
        assertEquals(listOf("水费"), runBlocking { desk.matters() }.map { it.title })
        assertEquals(emptyList<HandoffTicket>(), runBlocking { app.graph.handoff.tickets() })
        assertEquals(listOf(true, false), listOf(picture, own).map(app.graph.files::intact))
    }

    @Test
    fun `意见取回来就留在手机上，离开再回来、帮手先结束了都还看得到`() {
        val id = start(*DEPOSIT)
        handOver(id)
        openHelper(id).use {
            see("把扣款列清楚")
            see("不用再看了")
        }
        desktop.ended = true
        openHelper(id).use {
            see("这次移交已经结束了")
            see("把扣款列清楚")
            shot("30-ended")
            reach("看完了，收起来")
            tap("看完了，收起来")
            waitFor("手机上的存根删掉") { runBlocking { app.graph.handoff.ticket(id) } == null }
        }
        assertEquals("同一条意见只记一次", 1, matter(id).advice.size)
    }

    @Test
    fun `帮手的电脑关了，可以先在手机上结束`() {
        val id = start(*DEPOSIT)
        handOver(id)
        server.close()
        openHelper(id).use {
            see("暂时连不上服务器")
            tap("不用再看了，删掉中转的内容")
            see("没能删掉服务器上的那份")
            shot("31-stranded")
            tap("先在手机上结束")
            waitFor("手机上的存根删掉") { runBlocking { app.graph.handoff.ticket(id) } == null }
        }
    }

    /** 不走界面，直接交出去一件事，核对码也已经比对过。 */
    private fun handOver(id: String) =
        runBlocking {
            val address = checkNotNull(ServerAddress.parse("http://127.0.0.1:${server.port}"))
            val pairing = Pairing(address, SESSION, SealedChannel.encode(desktop.keys.public), app.clock.instant().plusSeconds(300))
            val gate = app.graph.gate
            val action = ExternalAction.HandOff("押金的材料", "{}", "电脑上的帮手")
            val aliases = AliasBook().apply { mask("房东李姐", listOf("房东李姐")) }
            app.graph.handoff.matched(checkNotNull(app.graph.handoff.deliver(checkNotNull(gate.approve(gate.preview(action), action.content)), pairing, id, aliases)))
        }

    private fun openHelper(id: String): ActivityScenario<MainActivity> =
        openMatter(id).also {
            press("更多")
            tap("请人帮忙看看")
        }

    private companion object {
        const val SESSION = "s-0123456789abcdef"
        const val ADVICE =
            """{"comment":"先请【自然人_001】把扣款列清楚，没争议的 2000 元先退。","laws":["civil-577"],"evidence_requests":["搬走那天的房间照片"],
            "draft_edits":[{"id":"d1","text":"【自然人_001】您好，麻烦列一下每笔扣款的金额和单据。","reason":"说具体要什么，对方不好含糊"}]}"""
    }
}
