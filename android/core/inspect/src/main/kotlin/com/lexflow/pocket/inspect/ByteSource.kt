package com.lexflow.pocket.inspect

import java.io.EOFException

/** 可以按位置读取的内容。视频动辄几百 MB，只读用得到的部分，不整个装进内存。 */
interface ByteSource {
    val size: Long

    /** 从 [offset] 起读 [length] 个字节。读不满就抛 [EOFException]，说明文件不完整。 */
    fun read(offset: Long, length: Int): ByteArray
}

class ArraySource(private val bytes: ByteArray) : ByteSource {
    override val size: Long get() = bytes.size.toLong()

    override fun read(offset: Long, length: Int): ByteArray {
        if (offset < 0 || length < 0 || offset + length > size) throw EOFException("文件不完整")
        return bytes.copyOfRange(offset.toInt(), offset.toInt() + length)
    }
}
