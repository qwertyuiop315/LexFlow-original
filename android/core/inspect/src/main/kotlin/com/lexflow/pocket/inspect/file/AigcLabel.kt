package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.file.container.Xmp
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * 国家标准 GB 45438-2025 规定写进文件里的标识。
 *
 * 附录 E 定了七个字段，写成一段 JSON。标准没有要求签名，谁都能改、能抄，
 * 所以只能说「文件里这么写着」；预留字段里的防护信息各家做法不同，也只照原样展示。
 */
internal data class AigcLabel(val place: String, val entries: List<Pair<String, String>>) {
    /** `Label` 只有三个值。填了别的就是不认识，照原样展示，不硬套。 */
    enum class Level(val code: String, val wording: String) { IS("1", "属于"), MAYBE("2", "可能"), SUSPECTED("3", "疑似") }

    val written: String? get() = this["Label"]
    val level: Level? get() = Level.entries.firstOrNull { it.code == written }
    val producer: String? get() = this["ContentProducer"]

    /** 附录 F 的示例图里，传播方的键名和附录 E 不一样，两种都有人用。 */
    val propagator: String? get() = this["ContentPropagator"] ?: this["Propagator"]

    private operator fun get(key: String): String? = entries.firstOrNull { it.first == key }?.second

    companion object {
        private const val NAME = "AIGC"
        private val LENIENT = Json { isLenient = true }

        /** 编码规则（TC260-PG-20252A）：第 3 位是 2 表示个人，后面 18 位可能是身份证号、手机号或护照号。 */
        private val PERSON = Regex("""\b(002[1-4])[0-9A-Z]{18}([0-9A-Z]{5})\b""")

        /** 各家写的位置五花八门，所以不按格式只看一处，所有文字都过一遍。同一份标识写了几处的只算一份。 */
        fun find(fields: List<Field>): List<AigcLabel> = fields.mapNotNull(::read).distinctBy { it.entries }

        private fun read(field: Field): AigcLabel? {
            val named = field.name.substringAfter(':').equals(NAME, ignoreCase = true)
            if (!named && "Label" !in field.value) return null
            val json = parse(field.value)
            val entries =
                when {
                    json != null && "Label" in json && (named || "ContentProducer" in json || NAME in field.value) ->
                        json.map { (key, value) -> key to ((value as? JsonPrimitive)?.content ?: value.toString()) }.filter { it.second.isNotEmpty() }
                    named -> listOf(field.name to field.value)
                    else -> return null
                }
            return AigcLabel(field.place, entries.map { (key, value) -> key to value.replace(PERSON, "$1（个人编号，已隐去）$2") })
        }

        /** 外面那层 `{"AIGC": …}` 有的写有的不写；还有的把 JSON 又转成了字符串，或者带着网页的转义符。 */
        private fun parse(text: String): JsonObject? {
            var rest = Xmp.unescape(text)
            repeat(3) {
                val element = json(if (rest.startsWith('"')) rest else rest.substring(rest.indexOf('{').coerceAtLeast(0), rest.lastIndexOf('}') + 1))
                val inner = (element as? JsonObject)?.let { it[NAME] ?: return it } ?: element
                if (inner is JsonObject) return inner
                rest = (inner as? JsonPrimitive)?.content ?: return null
            }
            return null
        }

        /** 标识只有一两层。套了很多层的不是标识，硬解析会把调用栈用光。 */
        private fun json(text: String): JsonElement? {
            if (text.count { it == '{' || it == '[' } > 50) return null
            return try {
                LENIENT.parseToJsonElement(text)
            } catch (_: SerializationException) {
                null
            }
        }
    }
}
