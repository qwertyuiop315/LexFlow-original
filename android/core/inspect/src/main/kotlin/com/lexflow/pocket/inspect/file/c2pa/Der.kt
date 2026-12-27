package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.loose
import java.math.BigInteger
import javax.security.auth.x500.X500Principal

/** 证书和时间戳用的 DER 编码：一个个带类型和长度的元素，可以往里套。 */
internal class Der private constructor(val tag: Int, private val bytes: ByteArray, private val start: Int, private val from: Int, private val to: Int) {
    val whole: ByteArray get() = bytes.copyOfRange(start, to)
    val content: ByteArray get() = bytes.copyOfRange(from, to)

    val children: List<Der> by lazy {
        val input = Cursor(bytes, from, to)
        generateSequence { if (input.left > 0) next(input) else null }.toList()
    }

    operator fun get(index: Int): Der = children.getOrNull(index) ?: throw BadFile("证书或时间戳的结构不对")

    val number: BigInteger get() = if (to > from) BigInteger(content) else throw BadFile("证书或时间戳的结构不对")

    /** 对象编号，如 `2.5.4.10`。前两节合在第一个数里，后面每个字节用 7 位，最高位表示还没完。 */
    val oid: String
        get() {
            val parts = mutableListOf<Long>()
            var part = 0L
            for (byte in content) {
                part = part shl 7 or (byte.toLong() and 0x7F)
                if (byte >= 0) {
                    parts += part
                    part = 0
                }
            }
            val first = parts.firstOrNull() ?: throw BadFile("证书或时间戳的结构不对")
            val top = minOf(first / 40, 2)
            return (listOf(top, first - top * 40) + parts.drop(1)).joinToString(".")
        }

    companion object {
        const val SEQUENCE = 0x30
        const val SET = 0x31
        const val OBJECT_ID = 0x06

        fun parse(bytes: ByteArray): Der = next(Cursor(bytes))

        private fun next(input: Cursor): Der {
            val start = input.at
            val tag = input.u8()
            val short = input.u8()
            val size = if (short < 0x80) short.toLong() else input.number((short and 0x7F).also { if (it !in 1..4) throw BadFile("证书或时间戳的结构不对") })
            if (size > input.left) throw BadFile("证书或时间戳不完整")
            val from = input.at
            input.skip(size.toInt())
            return Der(tag, input.bytes, start, from, input.at)
        }

        private const val ORGANIZATION = "2.5.4.10"
        private const val COMMON_NAME = "2.5.4.3"

        /** 证书上的单位名，没写就用通用名。 */
        fun name(principal: X500Principal): String {
            val parts = parse(principal.encoded).children.flatMap { it.children }.associate { it[0].oid to it[1].content.loose() }
            return parts[ORGANIZATION] ?: parts[COMMON_NAME] ?: principal.name
        }
    }
}
