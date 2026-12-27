package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.ByteSource
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.security.MessageDigest

/** 文件里有一段读不通。只影响这一段，前面读到的照样算数。 */
internal class BadFile(message: String) : IOException(message)

/** 在一段内存里往前读。每次都先看够不够，坏文件里写错的长度走不出这一段。 */
internal class Cursor(val bytes: ByteArray, var at: Int = 0, val end: Int = bytes.size, var little: Boolean = false) {
    val left: Int get() = end - at

    fun u8(): Int = number(1).toInt()

    fun u16(): Int = number(2).toInt()

    fun u32(): Long = number(4)

    fun u64(): Long = number(8)

    /** 四个字节的长度，后面必须真有这么多内容。 */
    fun length(): Int = u32().also { if (it > left) throw BadFile("写明的长度超出了这一段") }.toInt()

    fun number(size: Int): Long {
        val from = advance(size)
        return (0 until size).fold(0L) { sum, i -> sum shl 8 or (bytes[if (little) from + size - 1 - i else from + i].toLong() and 0xFF) }
    }

    fun take(count: Int = left): ByteArray = advance(count).let { bytes.copyOfRange(it, it + count) }

    /** 盒子类型、块名这类固定长度的代号。 */
    fun code(count: Int = 4): String = String(take(count), Charsets.ISO_8859_1)

    /** 到下一个 0 为止，0 也一并读走。 */
    fun untilZero(): ByteArray {
        val zero = (at until end).firstOrNull { bytes[it].toInt() == 0 } ?: throw BadFile("少了结尾的 0")
        return take(zero - at).also { at++ }
    }

    fun skip(count: Int): Cursor = apply { advance(count) }

    private fun advance(count: Int): Int {
        if (count < 0 || count > left) throw BadFile("内容不完整")
        return at.also { at += count }
    }
}

/** 数着读了多少次。坏文件能拆成几亿个小段来拖时间，到上限就不再往下看。 */
internal class Metered(private val source: ByteSource) : ByteSource {
    private var reads = 0
    override val size: Long get() = source.size

    override fun read(offset: Long, length: Int): ByteArray {
        if (++reads > MOST_READS) throw BadFile("分成的段太多")
        return source.read(offset, length)
    }

    private companion object {
        /** 几个 GB 的视频按 [CHUNK] 读完也只要两三万次。 */
        const val MOST_READS = 1_000_000
    }
}

/** 把一小段读进内存。[most] 挡住坏文件里离谱的长度。 */
internal fun ByteSource.cursor(at: Long, length: Long, most: Int = MOST_METADATA): Cursor {
    if (length < 0 || length > most) throw BadFile("这一段太长")
    return Cursor(read(at, length.toInt()))
}

/** 边读边算哈希，几百 MB 的视频也只占一小块内存。 */
internal fun ByteSource.digest(into: MessageDigest, from: Long, to: Long) {
    var at = from
    while (at < to) {
        into.update(read(at, minOf(CHUNK, to - at).toInt()))
        at += CHUNK
    }
}

/** 不少工具不按规定的编码写，所以先当 UTF-8，不通再按单字节读。 */
internal fun ByteArray.loose(): String =
    try {
        Charsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(this)).toString()
    } catch (_: CharacterCodingException) {
        String(this, Charsets.ISO_8859_1)
    }

/** 一段元数据最多读这么多。真实文件里最长的是工作流和缩略图，都在几 MB 以内。 */
internal const val MOST_METADATA = 16 shl 20

internal const val CHUNK = 256L shl 10

internal fun Collection<ByteArray>.join(): ByteArray {
    val all = ByteArray(sumOf { it.size })
    fold(0) { at, part -> (at + part.size).also { part.copyInto(all, at) } }
    return all
}
