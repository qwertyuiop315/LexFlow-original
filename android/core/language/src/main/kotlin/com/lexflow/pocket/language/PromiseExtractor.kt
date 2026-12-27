package com.lexflow.pocket.language

import com.lexflow.pocket.model.ChatMessage
import com.lexflow.pocket.model.PromiseCandidate
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.SpeechAct
import com.lexflow.pocket.model.Transcript
import java.time.Duration
import java.time.LocalDate

/** 逐条判断的结果，和原消息一一对应。 */
data class ReadMessage(val index: Int, val message: ChatMessage, val judgement: ActJudgement)

/** 读完一段聊天后得到的全部线索。 */
data class Reading(val messages: List<ReadMessage>, val promises: List<PromiseCandidate>, val settledHints: List<Int>)

/**
 * 从聊天记录里找出「谁答应了什么、多少钱、什么时候之前」。
 *
 * 真实聊天常把一句话拆成几条发，或者只回一个「周五」「可以」，单看一条看不出承诺。
 * 所以金额和时间允许从同一个人紧挨着的几条里补，也会看它在回答哪句话。
 */
class PromiseExtractor(private val classifier: ActClassifier = CueClassifier) {
    /** [subject] 是用户已经选定的事项（如「押金」），用来补全「退给你」这类省略说法。 */
    fun read(transcript: Transcript, subject: String? = null): Reading {
        val spoken = transcript.messages
        val read =
            spoken.mapIndexed { index, message ->
                val previous = spoken.take(index).lastOrNull { it.speaker != message.speaker && it.speaker != Speaker.SYSTEM }
                val utterance = Utterance(message.text, message.speaker, previous?.text)
                val judgement =
                    if (message.speaker == Speaker.SYSTEM) SYSTEM_TEXT else classifier.judge(utterance)
                ReadMessage(index, message, judgement)
            }
        val promises =
            read.mapNotNull { item ->
                when {
                    item.message.speaker == Speaker.SYSTEM -> null
                    item.judgement.act == SpeechAct.PROMISE || item.judgement.act == SpeechAct.PARTIAL ->
                        fromStatement(item, read, transcript, subject)
                    item.judgement.act == SpeechAct.AGREE -> fromAgreement(item, read, transcript, subject)
                    else -> null
                }
            }
        val settled =
            read.filter { it.message.speaker == Speaker.OTHER && SETTLED.containsMatchIn(it.message.text) }.map { it.index }
        return Reading(read, mergeRepeated(promises.filter(::worthAsking)), settled)
    }

    /** 没说钱也没说日子的话，对方说得够明确才提；自己随口说的不提，免得问用户一堆不相干的。 */
    private fun worthAsking(promise: PromiseCandidate): Boolean =
        promise.due != null || promise.amount != null || promise.by == Speaker.OTHER && promise.confidence >= CLEAR_ENOUGH

    private fun fromStatement(
        item: ReadMessage,
        all: List<ReadMessage>,
        transcript: Transcript,
        subject: String?,
    ): PromiseCandidate {
        val text = item.message.text
        val nearby = neighbours(item, all)
        val base = item.message.time ?: transcript.capturedAt
        val times = (listOf(text) + nearby).flatMap { DueDateParser.parse(it, base.toLocalDate()) }
        val due = times.firstOrNull { it.due != null && it.due.date >= base.toLocalDate() }?.due
        val amounts = AmountParser.parse(text)
        val partial = item.judgement.act == SpeechAct.PARTIAL
        // 「扣 300 剩下的退你」里的 300 是扣款，不是要给的钱。
        val amount = amounts.lastOrNull { !partial || !deducted(text, it) } ?: amounts.takeIf { !partial }?.firstOrNull()
        return PromiseCandidate(
            by = item.message.speaker,
            what = describe(text, nearby + contextBefore(item, all), subject),
            amount = amount?.money,
            due = due,
            condition = condition(text, base.toLocalDate()),
            partial = partial,
            quote = text,
            messageIndex = item.index,
            reasons = item.judgement.reasons + listOfNotNull(times.firstOrNull { it.due == null && due == null }?.reason),
            confidence = item.judgement.confidence * if (due?.certainty == null) WITHOUT_DATE else 1f,
        )
    }

    /** 「你把钥匙寄回来我就退」「没问题的话」。「周五的话」说的是时间，不算前提。 */
    private fun condition(text: String, saidOn: LocalDate): String? =
        CONDITION.find(text)?.let { it.groupValues[1].trim('，', ',', ' ') }
            ?: SUPPOSING.find(text)?.groupValues?.get(1)?.takeIf { DueDateParser.parse(it, saidOn).isEmpty() }

    /** 你提出了时间，对方回「可以」，也算答应了，但要让用户看清是由同意推出来的。 */
    private fun fromAgreement(
        item: ReadMessage,
        all: List<ReadMessage>,
        transcript: Transcript,
        subject: String?,
    ): PromiseCandidate? {
        val proposal = all.take(item.index).lastOrNull { it.message.speaker != Speaker.SYSTEM } ?: return null
        if (proposal.message.speaker == item.message.speaker || proposal.judgement.act != SpeechAct.DEMAND) return null
        val base = proposal.message.time ?: transcript.capturedAt
        val due =
            DueDateParser.parse(proposal.message.text, base.toLocalDate())
                .firstOrNull { it.due != null && it.due.date >= base.toLocalDate() }?.due ?: return null
        return PromiseCandidate(
            by = item.message.speaker,
            what = describe(proposal.message.text, emptyList(), subject),
            amount = AmountParser.parse(proposal.message.text).firstOrNull()?.money,
            due = due,
            quote = item.message.text,
            messageIndex = item.index,
            reasons = listOf("你提出「${proposal.message.text}」，对方回「${item.message.text}」"),
            confidence = AGREEMENT_CONFIDENCE,
        )
    }

    /** 同一个人前后几分钟内连着发的消息，中间没有别人插话。 */
    private fun neighbours(item: ReadMessage, all: List<ReadMessage>): List<String> {
        fun sameBurst(other: ReadMessage): Boolean {
            val first = item.message.time
            val second = other.message.time
            val close = first == null || second == null || Duration.between(first, second).abs() <= BURST
            return other.message.speaker == item.message.speaker && close
        }
        val after = all.drop(item.index + 1).takeWhile(::sameBurst).take(2)
        val before = all.take(item.index).takeLastWhile(::sameBurst).takeLast(2)
        return (after + before.reversed())
            .filter { it.judgement.act in FRAGMENT_ACTS }
            .map { it.message.text }
    }

    private fun contextBefore(item: ReadMessage, all: List<ReadMessage>): List<String> =
        all.take(item.index).takeLast(CONTEXT_MESSAGES).reversed().map { it.message.text }

    private fun describe(text: String, context: List<String>, subject: String?): String {
        val verb = VERBS.firstOrNull { it.first.containsMatchIn(text) }?.second
        val thing =
            THINGS.find(text)?.value
                ?: subject
                ?: context.firstNotNullOfOrNull { THINGS.find(it)?.value }
        return when {
            verb != null && thing != null -> verb + thing
            verb != null -> verb + "钱".takeIf { AmountParser.parse(text).isNotEmpty() }.orEmpty()
            thing != null -> "处理$thing"
            else -> "兑现答应的事"
        }
    }

    private fun deducted(text: String, mention: AmountMention): Boolean =
        DEDUCTION_BEFORE.containsMatchIn(text.substring(0, mention.span.start))

    /** 对方把同一件事又说了一遍（时间金额都没变）时，只保留最早那次。 */
    private fun mergeRepeated(promises: List<PromiseCandidate>): List<PromiseCandidate> =
        promises.distinctBy { listOf(it.by, it.what, it.amount, it.due?.date, it.condition, it.partial, it.due == null && it.amount == null && it.messageIndex >= 0) }

    private companion object {
        val SYSTEM_TEXT = ActJudgement(SpeechAct.CHAT, 1f, listOf("系统提示"))
        val BURST: Duration = Duration.ofMinutes(5)
        const val CONTEXT_MESSAGES = 6
        const val WITHOUT_DATE = 0.85f
        const val CLEAR_ENOUGH = 0.45f
        const val AGREEMENT_CONFIDENCE = 0.7f
        val FRAGMENT_ACTS = setOf(SpeechAct.INFORM, SpeechAct.CHAT, SpeechAct.AGREE, SpeechAct.PROMISE)

        val SETTLED = Regex("""已经?[^，。,.]{0,4}(?:转|退|付|打|还|补)|(?:转|退|打)(?:过去|给你|你)了|(?:钱|款)?(?:你)?(?:查收|收一下|看看到(?:账|没))""")
        val CONDITION = Regex("""^(?:只要|等|如果|要是)?((?:你|您)[^，。,.]{2,24}?)(?:的话)?[，,\s]*(?:我(?:们)?|这边)?(?:就|再|才|马上)""")
        val SUPPOSING = Regex("""(?:^|[，,。.!！\s])(?:如果|要是|只要)?([^，。,.!！\s]{2,16}?)的话[，,\s]""")
        val DEDUCTION_BEFORE = Regex("""(?:扣|减|抵)[^，。,.]{0,6}$""")
        val THINGS =
            Regex("""押金|定金|订金|保证金|工资|薪水|提成|加班费|奖金|报酬|学费|培训费|会员费|会费|余额|卡费|货款|退款|运费|差价|房租|租金|水电费|借款|赔偿|钥匙|发票|快递|合同|证明|材料|作业|部分|报告""")
        val VERBS =
            listOf(
                Regex("退") to "退",
                Regex("补") to "补",
                Regex("还(?!没|在|有|是|要|得|不)") to "还",
                Regex("赔") to "赔",
                Regex("发") to "发",
                Regex("结") to "结清",
                Regex("转|打(?!扫|电话|扰)|付|汇") to "付",
                Regex("修") to "维修",
                Regex("换") to "更换",
                Regex("寄|送") to "寄送",
                Regex("给") to "给",
                Regex("处理|解决|安排|办|搞定") to "处理",
            )
    }
}
