package com.lexflow.zuoshu.knowledge

import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.SpeechAct
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerializationException
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** 判断条件时用到的现状。由事项引擎从记录里算出来。 */
interface Circumstances {
    /** 过了约定日多少天；还没到期为负数，没有约定日为空。 */
    val overdueDays: Int?
    val lastReply: SpeechAct?
    val replyCounts: Map<SpeechAct, Int>

    /** 你最后一次联系对方后，对方多少天没有回复。 */
    val silentDays: Int?
    val evidenceReady: Double
    val missingElements: Set<String>
    val answers: Map<String, String>
    val amount: Money?
    val tried: Set<String>

    /** 离某个期限还有几天；已经过了的为负数，不算「快到了」。 */
    fun daysToLimit(limit: String): Int?
}

/** 知识包里 `when` 的内容：几个条件同时满足才算数。[limit] 是它看的那个期限，没有就为空。 */
@Serializable(with = ConditionSerializer::class)
class Condition internal constructor(private val tests: List<(Circumstances) -> Boolean>, val limit: String?) {
    fun holds(now: Circumstances): Boolean = tests.all { it(now) }
}

internal object ConditionSerializer : KSerializer<Condition> {
    override val descriptor: SerialDescriptor = JsonObject.serializer().descriptor

    override fun deserialize(decoder: Decoder): Condition {
        val rule = (decoder as JsonDecoder).decodeJsonElement().jsonObject
        if (rule.isEmpty()) throw SerializationException("when 不能为空")
        return Condition(rule.map { (name, value) -> test(name, value) }, rule[NEAR_LIMIT]?.jsonObject?.getValue("limit")?.jsonPrimitive?.content)
    }

    override fun serialize(encoder: Encoder, value: Condition) = throw SerializationException("知识包只读")

    /** 不认识的条件直接报错，避免剧本写错了却没人发现。 */
    private fun test(name: String, value: JsonElement): (Circumstances) -> Boolean =
        when (name) {
            "overdue_days_gte" -> value.jsonPrimitive.int.let { limit -> { now -> (now.overdueDays ?: Int.MIN_VALUE) >= limit } }
            "overdue_days_lt" -> value.jsonPrimitive.int.let { limit -> { now -> now.overdueDays?.let { it < limit } ?: false } }
            "silent_days_gte" -> value.jsonPrimitive.int.let { limit -> { now -> (now.silentDays ?: Int.MIN_VALUE) >= limit } }
            "evidence_ready_gte" -> value.jsonPrimitive.double.let { limit -> { now -> now.evidenceReady >= limit } }
            "evidence_ready_lt" -> value.jsonPrimitive.double.let { limit -> { now -> now.evidenceReady < limit } }
            "amount_gte" -> yuan(value).let { limit -> { now -> now.amount?.let { it >= limit } ?: false } }
            "amount_lt" -> yuan(value).let { limit -> { now -> now.amount?.let { it < limit } ?: false } }
            "element_missing" -> value.jsonPrimitive.content.let { id -> { now -> id in now.missingElements } }
            "tried" -> value.jsonPrimitive.content.let { id -> { now -> id in now.tried } }
            "not_tried" -> value.jsonPrimitive.content.let { id -> { now -> id !in now.tried } }
            "reply" -> act(value).let { act -> { now -> now.lastReply == act } }
            "reply_times_gte" -> {
                val act = act(value.jsonObject.getValue("act"))
                val times = value.jsonObject.getValue("times").jsonPrimitive.int
                ({ now -> (now.replyCounts[act] ?: 0) >= times })
            }
            "answer" -> {
                val question = value.jsonObject.getValue("question").jsonPrimitive.content
                val expected = value.jsonObject.getValue("is").jsonPrimitive.content
                ({ now -> now.answers[question] == expected })
            }
            NEAR_LIMIT -> {
                val limit = value.jsonObject.getValue("limit").jsonPrimitive.content
                val days = value.jsonObject.getValue("days").jsonPrimitive.int
                ({ now -> now.daysToLimit(limit)?.let { it in 0..<days } ?: false })
            }
            else -> throw SerializationException("不认识的条件：$name")
        }

    private const val NEAR_LIMIT = "days_to_limit_lt"

    private fun act(value: JsonElement): SpeechAct = SpeechAct.valueOf(value.jsonPrimitive.content)

    private fun yuan(value: JsonElement): Money = Money.yuan(value.jsonPrimitive.content.toBigDecimal())
}
