package com.lexflow.pocket.language

import com.lexflow.pocket.model.Ploy
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PloyReaderTest {
    private fun ploys(text: String) = PloyReader.read(text).associate { it.ploy to it.quote }

    @Test
    fun `冒充亲人借钱的话，每个套路都指出是哪一句`() {
        val found = ploys("妈，我手机摔坏了，这是我同学的微信。\n急用钱，先转5000给我，千万别跟爸说！")
        assertEquals("急用钱，先转5000给我，千万别跟爸说", found[Ploy.MONEY])
        assertTrue(Ploy.HURRY in found && Ploy.HUSH in found)
    }

    @Test
    fun `冒充客服和公检法、夸大宣传、引流也认得出`() {
        assertTrue(Ploy.AUTHORITY in ploys("您好，这里是某某银行客服，您的银行卡已被冻结"))
        assertTrue(Ploy.SECRET in ploys("把收到的验证码告诉我就行"))
        assertTrue(Ploy.ENDORSEMENT in ploys("知名教授亲测推荐，三天根治"))
        assertTrue(Ploy.PROFIT in ploys("跟着老师买，稳赚不赔"))
        assertTrue(Ploy.LEAD_AWAY in ploys("想了解的加我微信细聊"))
        assertTrue(Ploy.HUSH in ploys("先别告诉你妈转账的事"))
        assertTrue(Ploy.NEW_CONTACT in ploys("我换了个号，原来的微信登不上了"))
    }

    @Test
    fun `反诈提醒和平常聊天不算`() {
        listOf("请勿向陌生人转账，谨防诈骗", "银行绝不会索要验证码", "不要点陌生人发的链接", "如遇冒充客服，请立即报警", "晚上一起吃饭吗", "我到家了，明天见").forEach {
            assertTrue("$it → ${ploys(it)}", ploys(it).isEmpty())
        }
    }

    @Test
    fun `很长的句子只截取说到要害的那一段`() {
        val quote = ploys("这是一段很长很长的话".repeat(8) + "你先把保证金打过来再说" + "后面还有很多别的内容".repeat(4)).getValue(Ploy.MONEY)
        assertTrue(quote, "保证金" in quote && quote.length <= 50 && quote.startsWith("…") && quote.endsWith("…"))
    }
}
