package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.cursor
import com.lexflow.pocket.inspect.file.loose

/** WebP、WAV 和 AVI 都是 RIFF：一串带名字和长度的块，`LIST` 里面还能再放块。 */
internal class Riff(private val source: ByteSource, private val into: Contents) {
    /** WAV 每秒占多少字节，除一下就是时长。 */
    private var bytesPerSecond = 0L

    fun read() = into.attempt { chunks(12, source.size, "RIFF") }

    private fun chunks(from: Long, to: Long, place: String) {
        var at = from
        while (at + 8 <= to) {
            val head = little(at, 8)
            val name = head.code()
            val block = Block(name, at + 8, head.u32())
            into.attempt {
                if (name == "LIST" && place == "RIFF") {
                    chunks(block.start + 4, minOf(block.end, to), "RIFF ${little(block.start, 4).code()}")
                } else {
                    chunk(block, place)
                }
            }
            at = block.end + block.size % 2
        }
    }

    private fun chunk(block: Block, place: String) {
        fun body() = little(block.start, block.size)
        when (block.name) {
            "EXIF" -> Exif.read(body().take(), into)
            "XMP ", "_PMX" -> Xmp.read(body().take().loose(), into)
            "C2PA" -> into.addStore(body().take(), listOf(Block("C2PA", block.start - 8, block.size + 8 + block.size % 2)))
            "id3 ", "ID3 " -> Id3.read(source, block.start, into)
            "VP8X" -> body().skip(4).let { into.size(it.number(3).toInt() + 1, it.number(3).toInt() + 1) }
            "VP8 " -> little(block.start + 6, 4).let { into.size(it.u16() and 0x3FFF, it.u16() and 0x3FFF) }
            "VP8L" -> little(block.start + 1, 4).u32().toInt().let { into.size((it and 0x3FFF) + 1, (it shr 14 and 0x3FFF) + 1) }
            "avih" -> aviHeader(body())
            "fmt " -> bytesPerSecond = body().skip(8).u32()
            "data" -> if (bytesPerSecond > 0) into.seconds = minOf(block.size, source.size - block.start).toDouble() / bytesPerSecond
            else -> if (block.name == "AIGC" || place == "RIFF INFO") into.add(place, block.name, body().take().loose())
        }
    }

    private fun aviHeader(body: Cursor) {
        val microsPerFrame = body.u32()
        into.seconds = microsPerFrame * body.skip(12).u32() / 1e6
        into.size(body.skip(12).u32().toInt(), body.u32().toInt())
    }

    private fun little(at: Long, length: Long): Cursor = source.cursor(at, length).apply { little = true }
}
