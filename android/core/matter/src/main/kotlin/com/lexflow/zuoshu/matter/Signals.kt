package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.language.AmountParser
import com.lexflow.zuoshu.language.TextSimilarity
import com.lexflow.zuoshu.model.Money

/** 从别的应用的通知里看出的线索，只用来提醒，不会自动改动记录。 */
sealed interface Signal {
    val matter: Matter

    /** 有一笔钱和没兑现的金额对得上。 */
    data class LooksPaid(override val matter: Matter, val amount: Money) : Signal

    /** 正在等的那个人发来了消息。 */
    data class NewMessage(override val matter: Matter) : Signal
}

/**
 * 拿通知和没兑现的事比对。
 *
 * 只有用户打开了「留意到账和回复」才会运行，全部在手机上完成；
 * 对不上的通知看过就丢，不保存。
 */
object SignalReader {
    private val INCOME = Regex("""到账|入账|收款|收到|转入|存入|退款成功|已退款|向你转账|转账给你""")
    private val OUTGO = Regex("""支出|付款成功|转出|扣款|消费""")

    fun read(title: String, text: String, matters: List<Matter>): Signal? {
        val open = matters.filter { it.outcome == null }
        val content = "$title\n$text"
        if (INCOME.containsMatchIn(content) && !OUTGO.containsMatchIn(content)) {
            val amounts = AmountParser.parse(content).map { it.money }
            open.firstNotNullOfOrNull { matter -> matter.outstanding?.takeIf { it in amounts }?.let { Signal.LooksPaid(matter, it) } }?.let { return it }
        }
        val sender = TextSimilarity.normalized(title)
        return open.find { sender.isNotEmpty() && TextSimilarity.normalized(it.counterpart) == sender && it.awaitsReply }?.let(Signal::NewMessage)
    }

    private val Matter.awaitsReply: Boolean get() = pursuing && lastAction != null && unansweredReply == null
}
