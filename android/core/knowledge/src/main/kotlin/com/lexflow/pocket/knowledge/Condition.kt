package com.lexflow.pocket.knowledge

import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerializationException
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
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
    /** 各份材料里最明确的那个鉴别结论；还没有鉴别过为空。 */
    val verdict: Verdict?
    val media: Set<Media>
    val ploys: Set<Ploy>
    val lastReply: Stance?

    /** 对方刚回的话，还没应对；应对过了或者没回过为空。 */
    val unanswered: Stance?
    val replyCounts: Map<Stance, Int>

    /** 你最后一次联系对方后，对方多少天没有回复。 */
    val silentDays: Int?
    val evidenceReady: Double
    val missingElements: Set<String>
    val answers: Map<String, String>

    /** 已经填了的事实的编号。 */
    val knownFacts: Set<String>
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
    private val VERDICTS = ListSerializer(Verdict.serializer())

    override fun deserialize(decoder: Decoder): Condition {
        val input = decoder as JsonDecoder
        val rule = input.decodeJsonElement().jsonObject
        if (rule.isEmpty()) throw SerializationException("when 不能为空")
        return Condition(rule.map { (name, value) -> test(input, name, value) }, rule[NEAR_LIMIT]?.jsonObject?.getValue("limit")?.jsonPrimitive?.content)
    }

    override fun serialize(encoder: Encoder, value: Condition) = throw SerializationException("知识包只读")

    /** 不认识的条件直接报错，避免剧本写错了却没人发现。 */
    private fun test(input: JsonDecoder, name: String, value: JsonElement): (Circumstances) -> Boolean =
        when (name) {
            "verdict_in" -> input.json.decodeFromJsonElement(VERDICTS, value).let { wanted -> { now -> now.verdict in wanted } }
            "media" -> input.json.decodeFromJsonElement(Media.serializer(), value).let { wanted -> { now -> wanted in now.media } }
            "ploy" -> input.json.decodeFromJsonElement(Ploy.serializer(), value).let { wanted -> { now -> wanted in now.ploys } }
            "silent_days_gte" -> value.jsonPrimitive.int.let { limit -> { now -> (now.silentDays ?: Int.MIN_VALUE) >= limit } }
            "evidence_ready_gte" -> value.jsonPrimitive.double.let { limit -> { now -> now.evidenceReady >= limit } }
            "evidence_ready_lt" -> value.jsonPrimitive.double.let { limit -> { now -> now.evidenceReady < limit } }
            "amount_gte" -> yuan(value).let { limit -> { now -> now.amount?.let { it >= limit } ?: false } }
            "amount_lt" -> yuan(value).let { limit -> { now -> now.amount?.let { it < limit } ?: false } }
            "element_missing" -> text(value).let { id -> { now -> id in now.missingElements } }
            "element_ready" -> text(value).let { id -> { now -> id !in now.missingElements } }
            "fact_known" -> text(value).let { id -> { now -> id in now.knownFacts } }
            "fact_missing" -> text(value).let { id -> { now -> id !in now.knownFacts } }
            "tried" -> text(value).let { id -> { now -> id in now.tried } }
            "not_tried" -> text(value).let { id -> { now -> id !in now.tried } }
            "reply" -> stance(value).let { act -> { now -> now.lastReply == act } }
            "reply_times_gte" -> {
                val act = stance(value.jsonObject.getValue("act"))
                val times = value.jsonObject.getValue("times").jsonPrimitive.int
                ({ now -> (now.replyCounts[act] ?: 0) >= times })
            }
            "answer" -> {
                val question = text(value.jsonObject.getValue("question"))
                val expected = text(value.jsonObject.getValue("is"))
                ({ now -> now.answers[question] == expected })
            }
            NEAR_LIMIT -> {
                val limit = text(value.jsonObject.getValue("limit"))
                val days = value.jsonObject.getValue("days").jsonPrimitive.int
                ({ now -> now.daysToLimit(limit)?.let { it in 0..<days } ?: false })
            }
            else -> throw SerializationException("不认识的条件：$name")
        }

    private const val NEAR_LIMIT = "days_to_limit_lt"

    private fun text(value: JsonElement): String = value.jsonPrimitive.content

    private fun stance(value: JsonElement): Stance = Stance.valueOf(text(value))

    private fun yuan(value: JsonElement): Money = Money.yuan(text(value).toBigDecimal())
}
