package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.FactField
import com.lexflow.pocket.knowledge.FactKind
import com.lexflow.pocket.knowledge.Holds
import com.lexflow.pocket.privacy.AliasBook
import com.lexflow.pocket.privacy.SensitiveKind
import org.junit.Assert.assertEquals
import org.junit.Test

class PrivateWordsTest {
    private val book =
        LIKENESS_BOOK.copy(
            facts =
                LIKENESS_BOOK.facts +
                    FactField("poster", "发布者的账号", FactKind.TEXT, "要写清是谁", holds = Holds.PERSON) +
                    FactField("payee", "收款账户", FactKind.TEXT, "报案时要用", holds = Holds.ACCOUNT) +
                    FactField("platform", "在哪个平台", FactKind.TEXT, "找平台投诉"),
        )
    private val matter =
        faceStory().add(MatterEvent.FactNoted("poster", "好物君 8848")).add(MatterEvent.FactNoted("payee", "陈默 某某银行示例支行")).add(MatterEvent.FactNoted("platform", "示例视频平台")).matter

    @Test
    fun `双方的称呼、自己的联系方式和住址、剧本问到的人名和账号，都要换成代号`() {
        val known = matter.privateWords(book, Author("林小雨", "wx 示例", "示例镇东头第三家"))
        val sent = "我是林小雨，小雨也行，住示例镇东头第三家，加wx 示例。好物君8848（某某好物）在示例视频平台发的，钱转给陈默 某某银行示例支行。"
        assertEquals(
            "我是【自然人_001】，【自然人_002】也行，住【地址_001】，加【手机号_001】。【自然人_003】（【自然人_004】）在示例视频平台发的，钱转给【银行账户_001】。",
            AliasBook().mask(sent, known),
        )
    }

    @Test
    fun `聊天截图里朋友和群友的称呼，也要换成代号`() {
        val chat = Evidence("c1", "和周小林的聊天（12月1日）", EvidenceKind.SCREENSHOT, "从微信分享来的", people = listOf("周小林", "楼下水果店"))
        val known = faceStory().add(MatterEvent.EvidenceAdded(chat)).matter.privateWords(LIKENESS_BOOK, Author())
        assertEquals("和【自然人_001】的聊天（12月1日）：【自然人_002】说【自然人_003】在用", AliasBook().mask("和周小林的聊天（12月1日）：小林说楼下水果店在用", known))
    }

    @Test
    fun `设置里没填的就没有，不会把空白当成名字`() {
        assertEquals(setOf("某某好物", "好物"), faceStory().matter.privateWords(LIKENESS_BOOK, Author()).keys)
        assertEquals(setOf(SensitiveKind.PERSON), faceStory().matter.privateWords(LIKENESS_BOOK, Author()).values.toSet())
    }
}
