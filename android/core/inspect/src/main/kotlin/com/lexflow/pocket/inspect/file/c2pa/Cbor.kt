package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Cursor
import kotlin.collections.get as entry

/**
 * 最小的 CBOR（RFC 8949）解码，够读内容凭证就行。
 *
 * 映射读成 Map，数组读成 List，字节串读成 ByteArray，整数读成 Long。
 */
internal class Cbor private constructor(private val input: Cursor) {
    private var items = 0

    private fun value(depth: Int): Any? {
        if (depth > DEEPEST || ++items > MOST_ITEMS) throw BadFile("CBOR 太大或套得太深")
        val head = input.u8()
        val info = head and 0x1F
        return when (head shr 5) {
            0 -> size(info)
            1 -> -1 - size(info)
            2 -> input.take(count(info))
            3 -> String(input.take(count(info)), Charsets.UTF_8)
            4 -> list(info) { value(depth + 1) }
            5 -> list(info) { value(depth + 1) to value(depth + 1) }.toMap()
            6 -> size(info).let { value(depth + 1) } // 标签只说明后面的内容是日期、网址还是签名，用不上
            else -> simple(info)
        }
    }

    private fun size(info: Int): Long =
        when (info) {
            in 0..23 -> info.toLong()
            in 24..27 -> input.number(1 shl info - 24)
            else -> throw BadFile("CBOR 的长度读不懂")
        }

    /** 每一项至少占一个字节，写明的个数超过剩下的字节数，就是坏的。 */
    private fun count(info: Int): Int = size(info).let { if (it in 0..input.left) it.toInt() else throw BadFile("写明的长度超出了这一段") }

    /** 个数可以不写（31），一直读到结束符。规范不许这样写，但是真有工具这么写。 */
    private fun <T> list(info: Int, item: () -> T): List<T> {
        // 写明的个数不可信，读到一项才占一项的地方：一层层都按写明的个数占，几 MB 的凭证就能把内存占光。
        val all = mutableListOf<T>()
        if (info != 31) return all.apply { repeat(count(info)) { add(item()) } }
        while (input.bytes.getOrNull(input.at) != END) all += item()
        input.skip(1)
        return all
    }

    private fun simple(info: Int): Any? =
        when (info) {
            20 -> false
            21 -> true
            // 小数只出现在坐标这类字段里，用不上，跳过去就行。
            in 24..27 -> input.skip(1 shl info - 24).let { null }
            else -> null
        }

    companion object {
        private const val DEEPEST = 32
        private const val MOST_ITEMS = 200_000
        private const val END = 0xFF.toByte()

        fun decode(bytes: ByteArray): Any? = Cbor(Cursor(bytes)).value(0)

        /** 核对签名时要拼出当初签名的内容，得和对方逐字节一样，所以长度按规定用最短的写法。 */
        fun bytes(value: ByteArray): ByteArray = head(2, value.size) + value

        fun text(value: String): ByteArray = value.toByteArray().let { head(3, it.size) + it }

        private fun head(kind: Int, size: Int): ByteArray {
            val first = kind shl 5
            return when {
                size < 24 -> byteArrayOf((first or size).toByte())
                size < 1 shl 8 -> byteArrayOf((first or 24).toByte(), size.toByte())
                size < 1 shl 16 -> byteArrayOf((first or 25).toByte(), (size shr 8).toByte(), size.toByte())
                else -> byteArrayOf((first or 26).toByte(), (size shr 24).toByte(), (size shr 16).toByte(), (size shr 8).toByte(), size.toByte())
            }
        }
    }
}

/** 取字段。类型不对就当没有：内容是别人写的，什么都可能出现。 */
internal operator fun Any?.get(key: Any): Any? = (this as? Map<*, *>)?.entry(key)

internal fun Any?.text(key: Any): String? = this[key] as? String

internal fun Any?.bytes(key: Any): ByteArray? = this[key] as? ByteArray

internal fun Any?.number(key: Any): Long? = this[key] as? Long

internal fun Any?.list(key: Any): List<Any?> = this[key] as? List<*> ?: emptyList()
