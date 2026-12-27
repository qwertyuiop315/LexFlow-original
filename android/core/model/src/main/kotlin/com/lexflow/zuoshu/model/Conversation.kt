package com.lexflow.zuoshu.model

import kotlinx.serialization.Serializable

/** 一条消息是谁说的。以截图的人为「我」。 */
enum class Speaker { ME, OTHER, SYSTEM }

/**
 * 一句话在一件事里起的作用。
 *
 * 判断的是「这句话对办事意味着什么」，不是字面含义：「再等等吧」是拖延，
 * 「周五前转你」是承诺，即使两句都带着同意的口气。
 */
enum class SpeechAct(val label: String) {
    PROMISE("承诺"),
    ADMIT("承认"),
    DELAY("拖延"),
    REFUSE("拒绝"),
    PARTIAL("打折扣"),
    DENY("否认"),
    DEMAND("催要"),
    AGREE("同意"),
    INFORM("说明情况"),
    CHAT("闲聊"),
}

/** 日期有多确定。含糊说法（「过两天」）换算出的日期要让用户确认。 */
enum class Certainty { EXACT, APPROXIMATE }

/** 从一句话里换算出的日期，连同原文说法和换算依据一起保留。 */
@Serializable
data class DueDate(
    val date: Day,
    val phrase: String,
    val certainty: Certainty,
    val explanation: String,
)

/** 聊天记录中的一条消息。 */
@Serializable
data class ChatMessage(
    val speaker: Speaker,
    val text: String,
    val name: String? = null,
    val time: Moment? = null,
    /** 截图上没有逐条显示时间时，用最近一条时间推算，此处为 true。 */
    val timeInferred: Boolean = false,
    /** 出自第几张截图、在图上的位置，便于点开核对原文。 */
    val imageIndex: Int = 0,
    val box: Box? = null,
    val confidence: Float = 1f,
)

/** 从一张或多张截图还原出的聊天记录。 */
@Serializable
data class Transcript(
    val title: String?,
    val messages: List<ChatMessage>,
    val capturedAt: Moment,
    val group: Boolean = false,
)

/** 从一句话里读出的承诺，等用户确认后才算数。 */
@Serializable
data class PromiseCandidate(
    val by: Speaker,
    val what: String,
    val amount: Money? = null,
    val due: DueDate? = null,
    /** 兑现的前提，如「你把钥匙寄回来」。 */
    val condition: String? = null,
    val partial: Boolean = false,
    val quote: String,
    val messageIndex: Int,
    /** 为什么认为这是承诺，直接给用户看。 */
    val reasons: List<String> = emptyList(),
    val confidence: Float,
)
