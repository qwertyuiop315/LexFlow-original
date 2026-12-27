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
    fun `只回了一个日期时，看它在回答什么`() {
        assertEquals(PROMISE, judge("周五", OTHER, previous = "那什么时候能给我").act)
        assertTrue(judge("周五", OTHER, previous = "今天周几来着").act != PROMISE)
    }

    @Test
    fun `每个判断都带依据，线索少时把握低`() {
        val clear = judge("放心，周五前一定转给你")
        assertTrue(clear.reasons.toString(), clear.reasons.isNotEmpty() && clear.confidence > 0.6f)
        assertTrue(judge("那个事情我知道了我看看吧").confidence < 0.5f)
    }
}
