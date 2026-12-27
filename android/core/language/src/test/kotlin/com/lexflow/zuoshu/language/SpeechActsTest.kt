package com.lexflow.zuoshu.language

import com.lexflow.zuoshu.model.Speaker.ME
import com.lexflow.zuoshu.model.Speaker.OTHER
import com.lexflow.zuoshu.model.SpeechAct
import com.lexflow.zuoshu.model.SpeechAct.ADMIT
import com.lexflow.zuoshu.model.SpeechAct.AGREE
import com.lexflow.zuoshu.model.SpeechAct.CHAT
import com.lexflow.zuoshu.model.SpeechAct.DELAY
import com.lexflow.zuoshu.model.SpeechAct.DEMAND
import com.lexflow.zuoshu.model.SpeechAct.DENY
import com.lexflow.zuoshu.model.SpeechAct.INFORM
import com.lexflow.zuoshu.model.SpeechAct.PARTIAL
import com.lexflow.zuoshu.model.SpeechAct.PROMISE
import com.lexflow.zuoshu.model.SpeechAct.REFUSE
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SpeechActsTest {
    private fun judge(text: String, speaker: com.lexflow.zuoshu.model.Speaker = OTHER, previous: String? = null) =
        CueClassifier.judge(Utterance(text, speaker, previous))

    private fun check(expected: SpeechAct, vararg texts: String) {
        val wrong = texts.filter { judge(it).act != expected }.map { "$it → ${judge(it).act.label}" }
        assertTrue("应为${expected.label}：$wrong", wrong.isEmpty())
    }

    @Test
    fun `对方说的话`() {
        check(PROMISE, "周五前转给你", "明天把钱退你", "放心，月底一定结清", "我今晚给你转过去", "下周三财务上班就给你打款", "15号之前发", "会尽快安排，这周内处理完")
        check(DELAY, "再等等吧", "最近手头有点紧", "财务出差了，等他回来", "还在走流程", "你别催了", "过段时间给你", "老板还没批下来")
        check(REFUSE, "押金不退的", "这个退不了", "我们没办法给你退", "不可能给你这个钱", "你去告吧")
        check(PARTIAL, "扣300保洁费，剩下的退你", "只能退一半", "最多给你补五百块", "先给你转500")
        check(DENY, "我什么时候说过要退了", "没说过这话", "那不是我们弄坏的，跟我们没关系", "你记错了吧")
        check(ADMIT, "押金确实收了2800", "是还没发，忘了", "不好意思是我忘了")
        check(DEMAND, "你把钥匙先寄回来", "麻烦提供一下订单截图", "请发我一下收款账号")
        check(AGREE, "可以", "行，就这样", "好的好的", "没问题", "嗯嗯可以的")
        check(CHAT, "在吗", "哈哈哈", "[捂脸]", "早上好啊")
        check(INFORM, "地址是幸福路12号", "我们店周末不上班", "已经给你转过去了，查收一下")
    }

    @Test
    fun `同样的动词，方向不同意思就不同`() {
        assertEquals(DEMAND, judge("你周五之前退给我", ME).act)
        assertEquals(PROMISE, judge("我周五之前退给你", OTHER).act)
        assertEquals(PROMISE, judge("我明天把钥匙给你送过去", ME).act)
        assertEquals(DEMAND, judge("你上次说月底给我的", ME).act)
        assertEquals(DEMAND, judge("押金什么时候退呀", ME).act)
        assertEquals("「给不给」是追问，不是拒绝", DEMAND, judge("都拖了一个月了，到底给不给", ME).act)
        assertEquals("「该还了」不是已经还了", DEMAND, judge("钱该还了吧", ME).act)
        assertEquals("「发了工资」是时间，不是已经办完", PROMISE, judge("发了工资第一个还你").act)
    }

    @Test
    fun `提醒对方以前答应过，不算自己答应`() {
        listOf("说好周五前退的，麻烦您看一下", "不是说好月底结清吗", "上次说的是15号发工资", "说好的押金呢").forEach { assertEquals(it, DEMAND, judge(it, ME).act) }
        assertEquals("自己定的事还是自己的", PROMISE, judge("我说好了周五把钥匙给你送过去", ME).act)
    }

    @Test
    fun `有前提的答应，和只提条件不给话，分得开`() {
        check(PROMISE, "你先把钥匙还回来，验完房一分不少打给你", "你把钥匙寄回来我就退你", "房子没问题就退", "你先别急，验收完再给你转过去")
        check(DEMAND, "你先把钥匙还回来", "你把发票寄给我")
        assertEquals("后半句是拒绝", REFUSE, judge("你先把钥匙还回来，押金不会退给你的").act)
    }

    @Test
    fun `没给准日子的场面话算拖延`() {
        check(DELAY, "这事得看上面怎么定", "我也不知道什么时候能批下来", "最近店里效益不行，大家都体谅一下", "再给我几天时间", "我正在想办法凑钱")
        check(DELAY, "您的心情我们理解，稍后会有专员跟进", "已经帮您反馈给财务了", "这边给您登记了，请耐心等待")
        check(PROMISE, "已经给您登记了，明天给您退款", "退款会原路返回，3个工作日内到账")
    }

    @Test
    fun `「不」字不一定是拒绝`() {
        check(PROMISE, "不过周五肯定退给你", "一分不少给你结清")
        check(REFUSE, "不给退", "这个不能退的", "不可能退给你", "押金不会退给你的", "周五来也不会给你退的")
        check(DELAY, "周五前退不了", "这个月发不了，下个月再说")
        check(PROMISE, "周五前押金能退，清洁费不退", "我又不是不给你，月底就转")
    }

    @Test
    fun `只回了一个日期时，看它在回答什么`() {
        assertEquals(PROMISE, judge("周五", OTHER, previous = "那什么时候能给我").act)
        assertTrue(judge("周五", OTHER, previous = "今天周几来着").act != PROMISE)
    }

    @Test
    fun `起点未知的期限也是期限，不用句向量就能认出来`() {
        listOf("亲，收到退货后48小时内给您退款259元哦", "交房后7天内退押金", "活动结束后三个工作日内给你结工资").map { it to judge(it) }.forEach { (text, judged) ->
            assertEquals(text, PROMISE, judged.act)
            assertTrue("$text ${judged.confidence}", judged.confidence >= 0.4f)
        }
    }

    @Test
    fun `每个判断都带依据，线索少时把握低`() {
        val clear = judge("放心，周五前一定转给你")
        assertTrue(clear.reasons.toString(), clear.reasons.isNotEmpty() && clear.confidence > 0.6f)
        assertTrue(judge("那个事情我知道了我看看吧").confidence < 0.5f)
    }
}
