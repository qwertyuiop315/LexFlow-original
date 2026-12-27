package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Cursor

/**
 * JUMBF 的超盒：有种类、有标签，里面放数据或者别的超盒。内容凭证就是一层层套起来的超盒。
 *
 * 各层都指向同一份字节，不逐层复制。
 */
internal class Jumbf private constructor(
    val kind: String,
    val label: String,
    val boxes: List<Jumbf>,
    private val contents: Map<String, Cursor>,
    private val whole: Cursor,
) {
    private val byLabel by lazy { boxes.groupBy { it.label } }
    private val digests = mutableMapOf<String, ByteArray>()

    /** 同名的有两个时说不清指的是哪一个，当作没找到。 */
    fun find(label: String): Jumbf? = byLabel[label]?.singleOrNull()

    /** 里面的内容已经抹成了 0。按规定删掉一条说明时，有的工具连盒子一起去掉，有的只抹掉内容。 */
    val blank: Boolean get() = boxes.isEmpty() && contents.values.all { body -> (body.at until body.end).all { body.bytes[it].toInt() == 0 } }

    fun content(type: String): ByteArray? = contents[type]?.let { it.bytes.copyOfRange(it.at, it.end) }

    /** 按规范，超盒的哈希不包括它自己开头 8 个字节的盒头。算过的记着，免得坏文件上万次地指向同一个大盒子。 */
    fun digest(algorithm: String?): ByteArray? {
        val hash = digestOf(algorithm) ?: return null
        return digests.getOrPut(hash.algorithm) { hash.apply { update(whole.bytes, whole.at, whole.left) }.digest() }
    }

    private class Reader {
        private var count = 0

        fun superbox(whole: Cursor, depth: Int): Jumbf {
            if (depth > DEEPEST || ++count > MOST_BOXES) throw BadFile("凭证的盒子太多或套得太深")
            val inside = Cursor(whole.bytes, whole.at, whole.end)
            val (type, about) = next(inside)
            if (type != "jumd") throw BadFile("凭证的盒子没有说明")
            val kind = about.code()
            val flags = about.skip(12).u8()
            val label = if (flags and 2 != 0) String(about.untilZero(), Charsets.UTF_8) else ""
            val boxes = mutableListOf<Jumbf>()
            val contents = mutableMapOf<String, Cursor>()
            while (inside.left > 0) {
                val (name, body) = next(inside)
                if (name == "jumb") boxes += superbox(body, depth + 1) else contents[name] = body
            }
            return Jumbf(kind, label, boxes, contents, whole)
        }

        /** 读出下一个盒子的类型和内容范围，并走到它后面。 */
        fun next(from: Cursor): Pair<String, Cursor> {
            val start = from.at
            val short = from.u32()
            val type = from.code()
            val size =
                when (short) {
                    0L -> (from.end - start).toLong()
                    1L -> from.u64()
                    else -> short
                }
            val body = from.at
            if (size < body - start || size > from.end - start) throw BadFile("凭证的盒子长度不对")
            from.at = start + size.toInt()
            return type to Cursor(from.bytes, body, from.at)
        }
    }

    companion object {
        private const val DEEPEST = 8
        private const val MOST_BOXES = 10_000

        fun parse(bytes: ByteArray): Jumbf {
            val reader = Reader()
            val (type, body) = reader.next(Cursor(bytes))
            if (type != "jumb") throw BadFile("不是凭证")
            return reader.superbox(body, 0)
        }
    }
}
