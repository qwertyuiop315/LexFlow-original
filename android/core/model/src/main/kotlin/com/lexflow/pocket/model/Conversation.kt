package com.lexflow.pocket.model

import kotlinx.serialization.Serializable

/** 一条消息是谁说的。以截图的人为「我」。 */
enum class Speaker { ME, OTHER, SYSTEM }

/** 平台、商家或发布者回话的态度。看的是这句话对办事意味着什么，不是字面客不客气。 */
enum class Stance(val label: String) {
    DONE("已经处理"),
    AGREE("答应处理"),
    PARTIAL("只处理一部分"),
    ASK_MORE("要补材料"),
    DELAY("让再等等"),
    DENY("不承认"),
    REFUSE("拒绝"),
    INFORM("说明情况"),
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
