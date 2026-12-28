package com.lexflow.pocket.platform

import android.content.Context
import android.content.Intent
import com.lexflow.pocket.handoff.Direction
import com.lexflow.pocket.handoff.Pairing
import com.lexflow.pocket.handoff.Sealed
import com.lexflow.pocket.handoff.SealedChannel
import com.lexflow.pocket.handoff.ServerAddress
import com.lexflow.pocket.handoff.TamperedException
import com.lexflow.pocket.matter.Approval
import com.lexflow.pocket.matter.ConfirmationGate
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.platform.actions.ActionRunner
import com.lexflow.pocket.platform.net.CloudAssist
import com.lexflow.pocket.platform.net.HandoffDesk
import com.lexflow.pocket.platform.net.HandoffTicket
import com.lexflow.pocket.platform.net.MeteredHttp
import com.lexflow.pocket.platform.net.ServerException
import com.lexflow.pocket.platform.storage.NoteStore
import com.lexflow.pocket.platform.storage.OutboundLedger
import com.lexflow.pocket.platform.storage.PocketDatabase
import com.lexflow.pocket.platform.storage.SecretBox
import com.lexflow.pocket.privacy.AliasBook
import java.security.KeyPair
import java.time.Instant
import java.time.LocalDate
import javax.crypto.spec.SecretKeySpec
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.SocketEffect
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment

/** 离开手机的每一条路：必须先确认、都要记账、服务器拿不到明文。 */
@RunWith(RobolectricTestRunner::class)
class OutboundTest {
    private val context: Context = RuntimeEnvironment.getApplication()
    private val box = SecretBox(SecretKeySpec(ByteArray(32) { 7 }, "AES"))
    private val database = PocketDatabase.inMemory(context)
    private val now = Instant.ofEpochSecond(1_800_000_000)
    private val ledger = OutboundLedger(database.outbound(), box) { now }
    private val gate = ConfirmationGate { now }
    private val runner = ActionRunner(context, gate, ledger)
    private val http = MeteredHttp(ledger)
    private val server = MockWebServer().apply { start() }
    private val address = checkNotNull(ServerAddress.parse("http://127.0.0.1:${server.port}"))

    @After
    fun close() {
        server.close()
        database.close()
    }

    private fun approve(action: ExternalAction): Approval = checkNotNull(gate.approve(gate.preview(action)))

    @Test
    fun `确认过才能打开系统界面，一次凭证只能用一次，并且留下记录`() =
        runBlocking {
            val approval = approve(ExternalAction.SendText("请删掉这条内容", "发给示例鲜果旗舰店"))
            val intent = checkNotNull(runner.open(approval))
            assertEquals(Intent.ACTION_CHOOSER, intent.action)
            assertNull(runner.open(approval))
            val entry = ledger.entries.first().single()
            assertEquals(listOf("发送文字", "发给示例鲜果旗舰店", "请删掉这条内容"), listOf(entry.action, entry.destination, entry.content))
        }

    @Test
    fun `打电话只到拨号界面，写日历也由用户按保存，打开的只能是网址`() =
        runBlocking {
            assertEquals(Intent.ACTION_DIAL, runner.open(approve(ExternalAction.Dial("96110", "反诈劝阻咨询专线")))!!.action)
            assertEquals(Intent.ACTION_INSERT, runner.open(approve(ExternalAction.AddToCalendar("看平台处理了没有", LocalDate.of(2026, 12, 4))))!!.action)
            assertEquals(Intent.ACTION_VIEW, runner.open(approve(ExternalAction.OpenSite("http://zxfw.court.gov.cn", "人民法院在线服务")))!!.action)
            assertThrows(IllegalArgumentException::class.java) { runBlocking { runner.open(approve(ExternalAction.OpenSite("content://com.example/secret", "网站"))) } }
            Unit
        }

    @Test
    fun `移交时服务器只看得到密文，电脑能解开，意见回来换成真名`() =
        runBlocking {
            val desktop = SealedChannel.newKeyPair()
            val pairing = Pairing(address, "s-0123456789abcdef", SealedChannel.encode(desktop.public), now.plusSeconds(300))
            val aliases = AliasBook()
            val text = aliases.mask("林小雨的脸被拿去卖货", listOf("林小雨"))
            server.enqueue(MockResponse.Builder().body("""{"phone_token":"t1"}""").build())
            val desk = HandoffDesk(http, NoteStore(database.notes(), box), runner) { now }
            val ticket = checkNotNull(desk.deliver(approve(ExternalAction.HandOff(text, text, "电脑", listOf("e1", "e2"))), pairing, "m1", aliases))

            val delivered = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
            assertFalse("卖货" in delivered.toString() || "小雨" in delivered.toString())
            val channel = SealedChannel.onDesktop(pairing.session, desktop, delivered.getValue("phone_key").jsonPrimitive.content)
            val sealed = Json.decodeFromJsonElement(Sealed.serializer(), delivered.getValue("sealed"))
            assertEquals(text, String(channel.open(Direction.TO_DESKTOP, sealed)))
            assertEquals(channel.checkCode, ticket.checkCode)
            assertThrows("没比对核对码，原文件不传", IllegalStateException::class.java) { runBlocking { desk.sendFiles(ticket) { ByteArray(1) } } }
            assertEquals(1, server.requestCount)
            desk.matched(ticket)
            // 第一份传到了，第二份断在半路：记住还差哪份，下次只传那一份。
            server.enqueue(MockResponse.Builder().code(204).build())
            server.enqueue(MockResponse.Builder().code(503).build())
            assertThrows(ServerException::class.java) { runBlocking { desk.sendFiles(checkNotNull(desk.ticket("m1"))) { "原文件 $it".toByteArray() } } }
            assertEquals(listOf("e2"), checkNotNull(desk.ticket("m1")).unsent)
            server.enqueue(MockResponse.Builder().code(204).build())
            assertEquals(emptyList<String>(), desk.sendFiles(checkNotNull(desk.ticket("m1"))) { "原文件 $it".toByteArray() }.unsent)
            val upload = server.takeRequest()
            assertEquals(listOf("e2", "e2"), List(2) { server.takeRequest().target.substringAfterLast('/') })
            assertTrue(upload.target, upload.target.endsWith("/files/e1"))
            val content = upload.body!!.toByteArray()
            assertArrayEquals("和电脑端用同一把钥匙加密", channel.sealFile("e1", "原文件 e1".toByteArray(), nonce = content.copyOf(12)), content)

            val advice = channel.seal(Direction.TO_PHONE, """{"comment":"请【自然人_001】先通知平台"}""".toByteArray())
            server.enqueue(MockResponse.Builder().body("""{"advice":[${Json.encodeToString(Sealed.serializer(), advice)}]}""").build())
            assertEquals("请林小雨先通知平台", desk.collect(checkNotNull(desk.ticket("m1"))).ticket.advice.single().comment)
            assertEquals("Bearer t1", server.takeRequest().headers["Authorization"])

            // 第二条到了，只接在后面；手机上一直留着，对方先结束了也看得到。
            val later = channel.seal(Direction.TO_PHONE, """{"comment":"补一张自己的原照片"}""".toByteArray())
            server.enqueue(MockResponse.Builder().body("""{"advice":[${listOf(advice, later).joinToString(",") { Json.encodeToString(Sealed.serializer(), it) }}]}""").build())
            desk.collect(checkNotNull(desk.ticket("m1")))
            val kept = checkNotNull(desk.ticket("m1"))
            assertEquals(listOf("请林小雨先通知平台", "补一张自己的原照片"), kept.advice.map { it.comment })
            assertTrue(kept.confirmed)
        }

    @Test
    fun `应答丢在路上，同一份原样再交一次；服务器明确不收就不再试`() =
        runBlocking {
            val desk = HandoffDesk(http, NoteStore(database.notes(), box), runner) { now }
            server.enqueue(MockResponse.Builder().onResponseStart(SocketEffect.CloseSocket()).build())
            assertEquals("t1", desk.handOver("m1").token)
            val (first, second) = List(2) { server.takeRequest().body!!.utf8() }
            assertEquals("一字不差，服务器才认得", first, second)
            server.enqueue(MockResponse.Builder().code(409).body("""{"detail":"这张二维码已经用过了"}""").build())
            assertEquals(409, assertThrows(ServerException::class.java) { runBlocking { desk.handOver("m2") } }.status)
            assertEquals(3, server.requestCount)
        }

    /** 交出去一件事，返回存根。 */
    private suspend fun HandoffDesk.handOver(matter: String, keys: KeyPair = SealedChannel.newKeyPair()): HandoffTicket {
        val desktop = SealedChannel.encode(keys.public)
        server.enqueue(MockResponse.Builder().body("""{"phone_token":"t1"}""").build())
        return checkNotNull(deliver(approve(ExternalAction.HandOff("一件事", "一件事", "电脑")), Pairing(address, "s-0123456789abcdef", desktop, now.plusSeconds(300)), matter, AliasBook()))
    }

    @Test
    fun `对方先结束了也能收尾，服务器出错就留着存根再试`() =
        runBlocking {
            val desk = HandoffDesk(http, NoteStore(database.notes(), box), runner) { now }
            val ticket = desk.handOver("m1")
            server.enqueue(MockResponse.Builder().code(500).build())
            assertThrows(ServerException::class.java) { runBlocking { desk.close(ticket) } }
            assertNotNull(desk.ticket("m1"))
            server.enqueue(MockResponse.Builder().code(404).body("""{"detail":"这次移交已经结束或过期"}""").build())
            desk.close(ticket)
            assertNull(desk.ticket("m1"))
        }

    @Test
    fun `两个页面拿着同一张存根，谁也不盖掉谁，同一条意见只算一次`() =
        runBlocking {
            val desktop = SealedChannel.newKeyPair()
            val desk = HandoffDesk(http, NoteStore(database.notes(), box), runner) { now }
            val stale = desk.handOver("m1", desktop)
            desk.matched(stale)
            val channel = SealedChannel.onDesktop(stale.session, desktop, stale.phoneKey)
            val body = """{"advice":[${Json.encodeToString(Sealed.serializer(), channel.seal(Direction.TO_PHONE, """{"comment":"先通知平台"}""".toByteArray()))}]}"""
            repeat(2) { server.enqueue(MockResponse.Builder().body(body).build()) }
            assertEquals(listOf(1, 0), List(2) { desk.collect(stale).fresh.size })
            assertTrue("手里的旧存根不会把核对过的盖回去", checkNotNull(desk.ticket("m1")).confirmed)

            server.enqueue(MockResponse.Builder().code(204).build())
            desk.close(stale)
            server.enqueue(MockResponse.Builder().body(body).build())
            val late = assertThrows(ServerException::class.java) { runBlocking { desk.collect(stale) } }
            assertTrue(late.gone)
            assertNull("已经结束的不会又冒出来", desk.ticket("m1"))
        }

    @Test
    fun `回来的不是我们要的内容，说清楚，不闪退`() =
        runBlocking {
            val desk = HandoffDesk(http, NoteStore(database.notes(), box), runner) { now }
            val ticket = desk.handOver("m1")
            server.enqueue(MockResponse.Builder().body("<html>请先登录</html>").build())
            assertEquals("服务器返回的内容不对，请检查地址", assertThrows(ServerException::class.java) { runBlocking { desk.collect(ticket) } }.message)
            for (sealed in listOf("""{"nonce":"","ciphertext":""}""", """{"nonce":"**","ciphertext":"!!"}""", """{"nonce":"AAAAAAAAAAAAAAAA","ciphertext":"AAAA"}""")) {
                server.enqueue(MockResponse.Builder().body("""{"advice":[$sealed]}""").build())
                assertThrows(sealed, TamperedException::class.java) { runBlocking { desk.collect(ticket) } }
            }
        }

    @Test
    fun `删事情时收回移交，连不上服务器也不耽误删本机的`() =
        runBlocking {
            val notes = NoteStore(database.notes(), box)
            val desk = HandoffDesk(http, notes, runner) { now }
            desk.handOver("m1")
            desk.handOver("m2")
            assertEquals(setOf("m1", "m2"), desk.tickets().map { it.matter }.toSet())
            server.close()
            desk.tickets().forEach { desk.withdraw(it) }
            assertEquals(emptyList<HandoffTicket>(), desk.tickets())
        }

    @Test
    fun `云端改写弄丢了占位符就不采用，流量和失败都有记录`() =
        runBlocking {
            val assist = CloudAssist(http, runner)
            val aliases = AliasBook()
            val masked = aliases.mask("请给我回电话 13800000000")
            fun ask() = approve(ExternalAction.AskCloud(masked, "云端"))
            server.enqueue(MockResponse.Builder().body("""{"text":"方便时请回电【手机号_001】。","notes":["语气更客气"]}""").build())
            assertEquals("方便时请回电13800000000。", assist.polish(ask(), address, "gentle", aliases)!!.text)
            server.enqueue(MockResponse.Builder().body("""{"text":"请尽快回电。"}""").build())
            assertThrows(ServerException::class.java) { runBlocking { assist.polish(ask(), address, "gentle", aliases) } }
            server.enqueue(MockResponse.Builder().code(429).body("""{"detail":"今天用得太多了，明天再试"}""").build())
            val refused = assertThrows(ServerException::class.java) { runBlocking { assist.polish(ask(), address, "gentle", aliases) } }
            assertEquals("今天用得太多了，明天再试", refused.message)
            val traffic = ledger.traffic.first()
            assertEquals(listOf(false, true, true), traffic.map { it.succeeded })
            assertTrue(traffic.all { it.sent > 0 && it.received > 0 && it.purpose == "云端润色" })
            assertFalse("13800000000" in server.takeRequest().body!!.utf8())
        }
}
