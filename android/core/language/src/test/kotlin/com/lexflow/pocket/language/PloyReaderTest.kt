package com.lexflow.pocket.language

import com.lexflow.pocket.model.Alarm
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.alarm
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

    @Test
    fun `付、交、缴、充值、押金、卡密也是要钱，打电话、交流、补偿不是`() {
        listOf("先交两千押金", "帮忙垫付一下", "去缴一下保证金", "给这个号充值500", "买几张礼品卡把卡密拍给我", "把钱存进这张卡").forEach {
            assertTrue(it, Ploy.MONEY in ploys(it))
        }
        listOf("打电话问一下12315", "我们先交流一下", "店家说补偿您一张券", "合同转发给我看看", "汇报一下进度").forEach { assertTrue("$it → ${ploys(it)}", Ploy.MONEY !in ploys(it)) }
    }

    @Test
    fun `说自己办不了，让人代付代买，也是套路`() {
        listOf("我在国外付不了款，帮我订张机票", "我微信限额了，你先替我转一下", "国外的卡无法付款").forEach { assertTrue("$it → ${ploys(it)}", Ploy.PROXY in ploys(it)) }
    }

    @Test
    fun `牵涉钱和密码，或者冒充公检法引人私聊，要先停手`() {
        listOf(
            "我是你舅舅，这是我的新号码。先转8000到这张卡上",
            "把收到的验证码告诉我就行",
            "您好，我是市公安局的民警，您名下的银行卡涉嫌洗钱。请加我的微信配合调查",
            "这里是反诈中心，您涉及一起案件，请找个没人的地方，不要挂断电话",
            "为了防止资金损失，请立即把钱转到安全账户",
        ).forEach { assertEquals(it, Alarm.STOP, alarm(PloyReader.read(it))) }
    }

    @Test
    fun `夹着「我不是骗子」「小心」这种话，要钱要码的那半句照样看`() {
        listOf(
            "我是京东客服，您误开了会员。我们不会让您损失一分钱的，请把钱转到安全账户，再把收到的验证码告诉我",
            "我不是骗子，马上转5000块钱到这个卡号，别跟爸说",
            "收到的验证码别告诉别人，发给我就行",
            "谨防诈骗，请把验证码发给我核对",
            "把刚才那个验证码123456发给我",
        ).forEach { assertEquals("$it → ${ploys(it)}", Alarm.STOP, alarm(PloyReader.read(it))) }
        assertEquals(Alarm.CHECK, alarm(PloyReader.read("我不小心把别人打伤了，急需一点钱，先借我五千")))
    }

    @Test
    fun `要害的话说在后面也认得出，不看哪句在前`() {
        val asks = listOf("给我发一下你的银行卡号", "然后把收到的验证码发给我")
        listOf(asks, asks.reversed()).forEach { assertEquals("$it", Alarm.STOP, alarm(PloyReader.read(it.joinToString("。")))) }
        assertEquals(Alarm.STOP, alarm(PloyReader.read("您好，我是您的客户经理。我这边是市公安局的民警，加我微信配合调查")))
    }

    @Test
    fun `亲友间也常说的话，只提醒核实`() {
        listOf("急用钱，借我五千", "你好，我是快递客服，您的包裹丢了，加我微信办理赔", "我没信号了，帮我订张票，要快点", "爷爷，我在医院，先转五百块给我交医药费").forEach {
            assertEquals("$it → ${ploys(it)}", Alarm.CHECK, alarm(PloyReader.read(it)))
        }
    }

    @Test
    fun `平常话、通知和推销不提醒`() {
        listOf(
            "您的验证码是123456，5分钟内有效，请勿泄露给他人",
            "您的验证码是123456，5分钟内有效。如非本人操作，请忽略",
            "【某某银行】您正在向张三转账5000元，验证码：654321，3分钟内有效，工作人员不会索取",
            "123456（登录验证码），请在10分钟内使用，不要把验证码告诉任何人",
            "真正的客服不会让你转账，也不会索要验证码",
            "提醒各位家长：凡是在群里收资料费，让你扫码转账的，都是骗子",
            "帮我带杯奶茶，回来转你",
            "房东说下周一退押金",
            "赶快点击链接领取优惠券",
            "国家反诈中心提醒：凡是要求转账到安全账户的都是诈骗",
            "老板，昨天买的那箱苹果坏了三个，能退点钱吗",
            "今天之前把报名表交给李老师",
        ).forEach { assertEquals("$it → ${ploys(it)}", Alarm.NONE, alarm(PloyReader.read(it))) }
    }
}
