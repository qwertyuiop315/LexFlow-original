package com.lexflow.pocket

import android.content.Intent
import android.net.Uri
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ActivityScenario
import com.lexflow.pocket.handoff.Direction
import com.lexflow.pocket.handoff.Pairing
import com.lexflow.pocket.handoff.Sealed
import com.lexflow.pocket.handoff.SealedChannel
import com.lexflow.pocket.handoff.ServerAddress
import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.matter.Draft
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.platform.net.HandoffTicket
import com.lexflow.pocket.privacy.AliasBook
import java.io.File
import java.time.Instant
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 扫电脑上的码，把一件事脱敏加密交给工作台，再把意见接回来。 */
class WorkbenchTest : ScreenTest() {
    /** 电脑那一侧：真的解密，真的加密回意见。中转服务器也由它扮演。 */
    private class Desktop : Dispatcher() {
        val keys = SealedChannel.newKeyPair()
        lateinit var channel: SealedChannel
        var received = ""
        val files = mutableMapOf<String, ByteArray>()
        var deleted = false

        /** 前几次传文件都断在半路。 */
        var dropped = 0

        /** 意见的明文，默认只有几句话和改过的稿子。 */
        var advice = ADVICE

        /** 对方先点了结束，服务器上什么都没有了。 */
        var ended = false

        override fun dispatch(request: RecordedRequest): MockResponse =
            when (if (ended) "ENDED" else request.method) {
                "ENDED" -> MockResponse.Builder().code(404).body("""{"detail":"这次移交已经结束或过期"}""").build()
                "PUT" if "/files/" in request.target && dropped-- > 0 -> MockResponse.Builder().code(503).build()
                "PUT" if "/files/" in request.target -> MockResponse.Builder().code(204).build().also { files[request.target.substringAfterLast('/')] = request.body!!.toByteArray() }
                "PUT" -> {
                    val body = Json.parseToJsonElement(request.body!!.utf8()).jsonObject
                    channel = SealedChannel.onDesktop(SESSION, keys, body.getValue("phone_key").jsonPrimitive.content)
                    received = channel.open(Direction.TO_DESKTOP, Json.decodeFromJsonElement(Sealed.serializer(), body.getValue("sealed"))).decodeToString()
                    MockResponse.Builder().body("""{"phone_token":"t1"}""").build()
                }
                "GET" -> MockResponse.Builder().body("""{"advice":[${Json.encodeToString(Sealed.serializer(), channel.seal(Direction.TO_PHONE, advice.toByteArray()))}]}""").build()
                else -> MockResponse.Builder().code(204).build().also { deleted = true }
            }
    }

    private val desktop = Desktop()
    private val server = MockWebServer().apply { dispatcher = desktop; start() }

    @After
    fun close() = server.close()

    @Test
    fun `称呼不出手机，原文件勾了才带，复核和改好的稿子回来换成真名`() {
        val poster = app.graph.files.save(File("src/test/resources/journey/poster.jpg").readBytes())
        val seen = Evidence("e1", "手机里的图片", EvidenceKind.PHOTO, "从别的应用分享来的", sha256 = poster, file = poster, inspection = MARKED)
        val draft = Draft("d1", "contact", "要求删除的消息", Tone.GENTLE, "示例鲜果旗舰店你好，请删掉这条内容。")
        val told = "小林：刚刷到一张卖苹果的海报，上面的人就是你吧？\n我：不是我，我没给谁拍过广告\n小林：真的一模一样，我还以为你接代言了"
        val chat = Evidence("e2", "和小林的聊天（12月1日）", EvidenceKind.SCREENSHOT, "从别的应用分享来的", text = told, people = listOf("小林"))
        val id = start(*LIKENESS, MatterEvent.EvidenceAdded(seen), MatterEvent.EvidenceAdded(chat), MatterEvent.EvidencePlaced("e2", "recognizable", "comments"), MatterEvent.DraftSaved(draft))
        desktop.advice = REVIEWED.replace("DIGEST", poster)
        val address = checkNotNull(ServerAddress.parse("http://127.0.0.1:${server.port}"))
        val code = Pairing(address, SESSION, SealedChannel.encode(desktop.keys.public), app.clock.instant().plusSeconds(300)).encode()

        // 用系统相机扫码也能进来，先问交哪件事。
        ActivityScenario.launch<MainActivity>(Intent(Intent.ACTION_VIEW, Uri.parse(code)).setClass(app, MainActivity::class.java)).use {
            see("要交哪件事？")
            tap("脸和声音被人用了")
            see("带上哪些内容")
            reach("手机里的图片")
            tap("手机里的图片")
            shot("24-pack")
            reach("先看看会发出什么")
            tap("先看看会发出什么")
            see("把这些内容交给工作台？")
            see("人脸和声音没有遮挡")
            shot("25-pack-confirm")
            tap("确认，加密发送")
            see("电脑上显示的是这四位数吗？")
            see(desktop.channel.checkCode.toList().joinToString(" "))
            shot("26-check-code")
            assertTrue("没比对之前，原文件不离开手机", desktop.files.isEmpty())
            desktop.dropped = 1
            tap("一样")
            see("还有 1 份原文件没传到")
            tap("接着传")
            waitFor("原文件传到") { desktop.files.isNotEmpty() }
            see("工作台复核")
            waitFor("刚才没传完的提示收起来") { compose.onAllNodesWithText("原文件没传完", substring = true).fetchSemanticsNodes().isEmpty() }
            shot("27-advice")
            reach("用这一版")
            tap("用这一版")
            see("已经换成这一版")
            assertTrue(matter(id).drafts.single().editedByUser)
            reach("不用再看了，删掉中转的内容")
            tap("不用再看了，删掉中转的内容")
            waitFor("服务器上的密文删掉") { desktop.deleted }
        }
        assertFalse("真名不能离开手机", "鲜果" in desktop.received || "小林" in desktop.received)
        assertTrue("工作台靠完整的类型才知道怎么打开", "\"image/jpeg\"" in desktop.received)
        val sealed = checkNotNull(desktop.files["e1"])
        assertArrayEquals("原文件加密后才传", desktop.channel.sealFile("e1", app.graph.files.read(poster), sealed.copyOf(12)), sealed)
        assertEquals("示例鲜果旗舰店你好，请在 12 月 4 日以前删掉这条内容。", matter(id).drafts.single().text)
        waitFor("手机上的钥匙和存根也删掉") { runBlocking { app.graph.handoff.ticket(id) } == null }
        openMatter(id).use {
            see("工作台复核过原文件")
            shot("32-reviewed")
        }
    }

    @Test
    fun `手机上只有线索，工作台查到了标识，结论跟着改`() {
        val digest = "a".repeat(64)
        val seen = Evidence("e1", "手机里的图片", EvidenceKind.PHOTO, "从别的应用分享来的", sha256 = digest, inspection = CLUES)
        val id = start(*LIKENESS, MatterEvent.EvidenceAdded(seen))
        desktop.advice = REVIEWED.replace("DIGEST", digest)
        handOver(id)
        openWorkbench(id).use { see("先通知平台") }
        assertEquals(Verdict.DECLARED, matter(id).finding?.verdict)
    }

    @Test
    fun `复核的不是手机上这一份就不收`() {
        val seen = Evidence("e1", "手机里的图片", EvidenceKind.PHOTO, "从别的应用分享来的", sha256 = "a".repeat(64), inspection = CLUES)
        val id = start(*LIKENESS, MatterEvent.EvidenceAdded(seen))
        desktop.advice = REVIEWED.replace("DIGEST", "b".repeat(64))
        handOver(id)
        openWorkbench(id).use { see("先通知平台") }
        assertEquals(Verdict.CLUES, matter(id).finding?.verdict)
    }

    @Test
    fun `删掉一件事，交出去的那份也从服务器上删，别的事还在用的原图留着`() {
        val picture = app.graph.files.save("同一张截图".toByteArray())
        val evidence = MatterEvent.EvidenceAdded(Evidence("e1", "和小林的聊天", EvidenceKind.SCREENSHOT, "从微信分享", sha256 = picture, file = picture))
        val own = app.graph.files.save("只有这件事用的原照片".toByteArray())
        val photo = MatterEvent.EvidenceAdded(Evidence("e2", "自己的原照片", EvidenceKind.PHOTO, "用户选择", sha256 = own, file = own))
        val id = start(*LIKENESS, evidence, photo)
        start(MatterEvent.Opened("另一件事"), MatterEvent.SituationChosen("rumor", "网上在传的消息"), evidence)
        handOver(id)
        openMatter(id).use {
            press("更多")
            tap("删除")
            see("最晚三天后自动删除")
            shot("33-delete")
            compose.onAllNodesWithText("删除").onLast().performClick()
            see("网上在传的消息")
        }
        assertTrue(desktop.deleted)
        assertEquals(1, runBlocking { desk.matters() }.size)
        assertEquals(emptyList<HandoffTicket>(), runBlocking { app.graph.handoff.tickets() })
        assertEquals(listOf(true, false), listOf(picture, own).map(app.graph.files::intact))
    }

    @Test
    fun `意见取回来就留在手机上，离开再回来、对方先结束了都还看得到`() {
        val id = start(*LIKENESS)
        handOver(id)
        openWorkbench(id).use {
            see("先通知平台")
            see("不用再看了")
        }
        desktop.ended = true
        openWorkbench(id).use {
            see("这次移交已经结束了")
            see("先通知平台")
            shot("34-ended")
            reach("看完了，收起来")
            tap("看完了，收起来")
            waitFor("手机上的存根删掉") { runBlocking { app.graph.handoff.ticket(id) } == null }
        }
        assertEquals("同一条意见只记一次", 1, matter(id).advice.size)
    }

    @Test
    fun `上次交的还没结束又扫了新码，回到上次那一次，不盖掉它的钥匙`() {
        val id = start(*LIKENESS)
        val before = handOver(id)
        val address = checkNotNull(ServerAddress.parse("http://127.0.0.1:${server.port}"))
        val code = Pairing(address, "s-fedcba9876543210", SealedChannel.encode(SealedChannel.newKeyPair().public), app.clock.instant().plusSeconds(300)).encode()
        ActivityScenario.launch<MainActivity>(Intent(Intent.ACTION_VIEW, Uri.parse(code)).setClass(app, MainActivity::class.java)).use {
            see("要交哪件事？")
            tap("脸和声音被人用了")
            see("先通知平台")
        }
        assertEquals(before.privateKey, runBlocking { app.graph.handoff.ticket(id) }?.privateKey)
    }

    @Test
    fun `自己的名字、电话和住址也换成代号，对方的账号也一样`() {
        runBlocking { app.graph.settings.update { it.copy(name = "林小雨", contact = "138 0000 0000", address = "示例镇东头第三家") } }
        val draft = Draft("d1", "contact", "要求删除的消息", Tone.GENTLE, "好物君8848：请删掉这条内容。林小雨，13800000000，示例镇东头第三家")
        start(*LIKENESS, MatterEvent.FactNoted("poster", "好物君 8848"), MatterEvent.DraftSaved(draft))
        val address = checkNotNull(ServerAddress.parse("http://127.0.0.1:${server.port}"))
        val code = Pairing(address, SESSION, SealedChannel.encode(desktop.keys.public), app.clock.instant().plusSeconds(300)).encode()
        ActivityScenario.launch<MainActivity>(Intent(Intent.ACTION_VIEW, Uri.parse(code)).setClass(app, MainActivity::class.java)).use {
            see("要交哪件事？")
            tap("脸和声音被人用了")
            see("带上哪些内容")
            reach("先看看会发出什么")
            tap("先看看会发出什么")
            see("把这些内容交给工作台？")
            tap("确认，加密发送")
            see("电脑上显示的是这四位数吗？")
        }
        listOf("小雨", "好物君", "8848", "138", "示例镇").forEach { assertFalse("$it 不该出手机：${desktop.received}", it in desktop.received) }
    }

    @Test
    fun `对方的电脑关了，可以先在手机上结束`() {
        val id = start(*LIKENESS)
        handOver(id)
        server.close()
        openWorkbench(id).use {
            see("暂时连不上服务器")
            tap("不用再看了，删掉中转的内容")
            see("没能删掉服务器上的那份")
            shot("35-stranded")
            tap("先在手机上结束")
            waitFor("手机上的存根删掉") { runBlocking { app.graph.handoff.ticket(id) } == null }
        }
    }

    /** 不走界面，直接交出去一件事，核对码也已经比对过。 */
    private fun handOver(id: String): HandoffTicket =
        runBlocking {
            val address = checkNotNull(ServerAddress.parse("http://127.0.0.1:${server.port}"))
            val pairing = Pairing(address, SESSION, SealedChannel.encode(desktop.keys.public), app.clock.instant().plusSeconds(300))
            val gate = app.graph.gate
            val action = ExternalAction.HandOff("一件事的材料", "{}", "工作台")
            val aliases = AliasBook().apply { mask("示例鲜果旗舰店", listOf("示例鲜果旗舰店")) }
            app.graph.handoff.matched(checkNotNull(app.graph.handoff.deliver(checkNotNull(gate.approve(gate.preview(action), action.content)), pairing, id, aliases)))
        }

    private fun openWorkbench(id: String): ActivityScenario<MainActivity> =
        openMatter(id).also {
            press("更多")
            tap("交给工作台复核")
        }

    private companion object {
        const val SESSION = "s-0123456789abcdef"

        /** 手机看那张海报的真实结果：文件里写着标识，画面模型没看出来。 */
        val MARKED =
            Inspection(
                Media.IMAGE, Arrival.SHARED, Verdict.DECLARED,
                listOf(
                    EvidenceCard("label", Basis.MARK, "文件里有国家标准规定的 AI 标识，写着属于人工智能生成合成内容。", "按规定，提供生成服务的一方要在文件里写上这个标识。", "这段文字没有签名保护，能改、能删，也能抄到别的文件里。"),
                    EvidenceCard("picture", Basis.MODEL, "看画面的模型给了 0.01 分。满分 1 分，越高越像 AI 图。", "支持不了任何一边。", "模型会看错。"),
                ),
                engine = listOf("GB 45438-2025", "community-forensics-int8"), at = Instant.EPOCH, millis = 900,
            )
        val CLUES = Inspection(Media.IMAGE, Arrival.SHARED, Verdict.CLUES, listOf(EvidenceCard("picture", Basis.MODEL, "画面里有些像 AI 做的痕迹。", "可以当线索。", "模型会看错。")), engine = listOf("community-forensics-int8"), at = Instant.EPOCH, millis = 900)
        const val ADVICE =
            """{"comment":"先通知平台下架，再和【自然人_001】谈赔偿。","laws":["civil-1019"],"evidence_requests":["你本人的照片、视频或录音"],
            "draft_edits":[{"id":"d1","text":"【自然人_001】你好，请在 12 月 4 日以前删掉这条内容。","reason":"写明日期，到期才好走下一步"}]}"""

        /** 复核过原文件的意见，DIGEST 换成那份文件的指纹。 */
        val REVIEWED =
            ADVICE.replaceFirst(
                "{",
                """{"reviews":[{"material":"e1","sha256":"DIGEST","verdict":"declared","cards":[{"id":"desk-origin","basis":"mark","observation":"文件里写明是 AI 生成，写在国家标准规定的 AI 标识里。",
                "support":"标识和凭证是随文件写进去的，可以当场打开文件核对原文，直接支持「这个文件是 AI 生成的」。","limit":"标识可以改，也可以删。它说明不了是谁做的，也说明不了 AI 做了多少。"}],
                "engine":["AICheck 0.2.0"],"on":"2026-12-01"}],""",
            )
    }
}
