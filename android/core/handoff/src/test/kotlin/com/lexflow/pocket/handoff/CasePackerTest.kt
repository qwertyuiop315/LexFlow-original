package com.lexflow.pocket.handoff

import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Reply
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.PloySign
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.privacy.AliasBook
import com.lexflow.pocket.privacy.SensitiveKind
import java.time.Instant
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CasePackerTest {
    private val pack = KnowledgePack.load { checkNotNull(javaClass.getResource("/sample/$it")).readText() }
    private val today = LocalDate.of(2026, 12, 3)
    private val aliases = AliasBook()
    private val packer = CasePacker(aliases, mapOf("李小美" to SensitiveKind.PERSON))

    private val matter =
        listOf(
            MatterEvent.Opened("李小美带货视频", "likeness", "李小美"),
            MatterEvent.EvidenceAdded(
                Evidence(
                    "v1", "李小美的视频", EvidenceKind.VIDEO, "短视频", Arrival.SHARED, "a".repeat(64), text = "下单找李小美 13800000000",
                    inspection =
                        Inspection(
                            Media.VIDEO, Arrival.SHARED, Verdict.CLUES, 
                            listOf(
                                EvidenceCard("m", Basis.MODEL, "李小美的脸在 3 秒处闪动", "有线索", "不能定论"),
                                EvidenceCard(EvidenceCard.SPOKEN, Basis.QUALITY, "听出来的话：「加我拿内部价」", "能找话术", "会听错", listOf("0:01 加我拿内部价")),
                            ),
                            listOf(PloySign(Ploy.LEAD_AWAY, "下单加李小美微信")), listOf("规则 1"), Instant.ofEpochSecond(1_800_000_000), 900,
                        ),
                ),
            ),
            MatterEvent.FactNoted("loss", "5000"),
            MatterEvent.FactNoted("found_on", "2026-12-01"),
            MatterEvent.QuestionAnswered("allowed", "no"),
            MatterEvent.ReplyReceived(Reply("r1", "我是李小美，不删", Stance.REFUSE, today)),
        ).fold(Matter("m1")) { matter, event -> matter.apply(event, Instant.ofEpochSecond(1_800_000_000)) }

    private fun pack(choice: PackingChoice) = packer.pack(Assessment(pack.playbook("likeness")!!, matter, today), choice)

    @Test
    fun `称呼和号码都换成占位符，默认不带材料文字和原文件`() {
        val packet = pack(PackingChoice(ask = "帮我看看李小美这条是不是合成的"))
        val sent = String(Packets.encode(packet))
        assertTrue(sent, "李小美" !in sent && "13800000000" !in sent)
        assertNull(packet.materials.single().text)
        assertNull(packet.materials.single().attachment)
        assertEquals("没选带文字，话术原句也不带", "", packet.materials.single().inspection!!.signs.single().quote)
        assertTrue("听出来的话也不带", "内部价" !in sent)
        assertEquals("李小美的视频", aliases.restore(packet.materials.single().title))
        assertEquals("""{"schema_version":2,"title":""", sent.take(28))
    }

    @Test
    fun `事实、结论和经过都带上，用户在确认页看得到每一项`() {
        val packet = pack(PackingChoice(evidenceText = true, attachments = mapOf("v1" to Attachment("video/mp4", 2_048_000)), ask = "请复核"))
        val shown = packet.readable()
        listOf("损失：5000 元", "发现的日子：2026 年 12 月 1 日", "你答应过对方使用吗？：没有", "手机初查：有 AI 线索", "连同原文件（视频，2000 KB）", "对方：拒绝").forEach {
            assertTrue("$it 不在：\n$shown", it in shown)
        }
        assertTrue("选了带文字，听出来的话就在", "加我拿内部价" in shown)
        assertTrue("每张卡的细节都会发出去，也要让人看到", "0:01 加我拿内部价" in shown)
        assertTrue("话术原句也一样", "话术：引你去别的地方，「下单加【自然人_001】微信」" in shown)
        assertEquals("说清是哪份材料，工作台才能核对", "a".repeat(64), packet.materials.single().sha256)
    }

    @Test
    fun `工作台的意见换回真名，复核结果原样保留`() {
        packer.pack(Assessment(pack.playbook("likeness")!!, matter, today), PackingChoice(ask = "看看"))
        val name = aliases.mask("李小美", listOf("李小美"))
        val json = """{"schema_version":2,"comment":"先通知平台，再联系$name","reviews":[{"material":"v1","sha256":"${"a".repeat(64)}","verdict":"clues","cards":[],"note":"$name 的脸有拼接"}]}"""
        val advice = Packets.decodeAdvice(json.toByteArray()).restored(aliases)
        assertEquals("先通知平台，再联系李小美", advice.comment)
        assertEquals("李小美 的脸有拼接", advice.reviews.single().note)
        assertEquals(Verdict.CLUES, advice.reviews.single().verdict)
    }
}
