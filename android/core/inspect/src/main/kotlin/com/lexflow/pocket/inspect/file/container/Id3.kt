package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.cursor
import com.lexflow.pocket.inspect.file.loose

/** ID3v2 标签：MP3 放在最前面，WAV 和 FLAC 里也会有。只读 2.3 和 2.4 版，更老的 2.2 版早已没有工具在写。 */
internal object Id3 {
    private const val HEADER = 10

    /** 从 [start] 起可能连着好几个标签，全部读完，返回后面内容的位置。 */
    fun read(source: ByteSource, start: Long, into: Contents): Long {
        var at = start
        while (at + HEADER <= source.size) {
            val head = source.cursor(at, HEADER.toLong())
            if (head.code(3) != "ID3") break
            val version = head.u8()
            val flags = head.skip(1).u8()
            val size = synchsafe(head.u32())
            val body = at + HEADER
            if (version == 3 || version == 4) into.attempt { frames(source.cursor(body, size), body, version, flags, into) }
            at = body + size
        }
        return at
    }

    private fun frames(raw: Cursor, start: Long, version: Int, flags: Int, into: Contents) {
        val padded = flags and 0x80 != 0
        val tag = if (padded && version == 3) Cursor(unpad(raw.bytes)) else raw
        if (flags and 0x40 != 0) tag.u32().let { tag.skip((if (version == 4) synchsafe(it) - 4 else it).toInt()) }
        while (tag.left > HEADER && tag.bytes[tag.at].toInt() != 0) {
            val name = tag.code()
            val size = tag.u32().let { if (version == 4) synchsafe(it) else it }
            val frameFlags = tag.u16()
            val at = start + tag.at
            val frame = tag.take(size.toInt())
            // 压缩和加密过的帧读不了，不当作文字硬读。
            if (frameFlags and (if (version == 4) 0x0C else 0xC0) != 0) continue
            into.attempt { frame(name, Cursor(if (padded && version == 4) unpad(frame) else frame), at, into) }
        }
    }

    private fun frame(name: String, body: Cursor, start: Long, into: Contents) {
        when {
            name == "TXXX" -> Text(body).let { text -> into.add("ID3", "TXXX:${text.next()}", text.rest()) }
            name.startsWith("T") -> into.add("ID3", name, Text(body).rest())
            name == "COMM" -> Text(body, skip = 3).let { text -> into.add("ID3", "COMM${text.next().let { if (it.isEmpty()) "" else ":$it" }}", text.rest()) }
            name == "PRIV" -> if (body.untilZero().loose() == "XMP") Xmp.read(body.take().loose(), into)
            name == "GEOB" -> {
                val text = Text(body)
                val mime = body.untilZero().loose()
                repeat(2) { text.next() } // 文件名和说明
                if (mime in STORE_TYPES) Block(name, start + body.at, body.left.toLong()).let { into.addStore(body.take(), listOf(it)) }
            }
        }
    }

    /** 帧里的文字。第一个字节说明用哪种编码，[skip] 是编码后面要跳过的字节数。 */
    private class Text(private val body: Cursor, skip: Int = 0) {
        private val encoding = body.u8()

        init {
            body.skip(skip)
        }

        /** 到结束符为止。 */
        fun next(): String {
            if (encoding == 0 || encoding == 3) return decode(body.untilZero())
            val from = body.at
            while (body.u16() != 0) Unit
            return decode(body.bytes.copyOfRange(from, body.at - 2))
        }

        fun rest(): String = decode(body.take())

        private fun decode(bytes: ByteArray): String =
            when (encoding) {
                1 -> String(bytes, Charsets.UTF_16)
                2 -> String(bytes, Charsets.UTF_16BE)
                else -> bytes.loose()
            }.removePrefix("\uFEFF")
    }

    /** 每个字节只用低 7 位，免得被播放器当成音频帧的开头。 */
    private fun synchsafe(value: Long): Long = (0 until 4).sumOf { (value shr it * 8 and 0x7F) shl it * 7 }

    /** 出于同样的原因，有的标签会在 0xFF 后面垫一个 0，读之前要去掉。 */
    private fun unpad(bytes: ByteArray): ByteArray = bytes.filterIndexed { i, byte -> !(byte.toInt() == 0 && i > 0 && bytes[i - 1].toInt() == -1) }.toByteArray()

    /** 旧版规范用的是后一个名字。 */
    private val STORE_TYPES = setOf("application/c2pa", "application/x-c2pa-manifest-store")
}
