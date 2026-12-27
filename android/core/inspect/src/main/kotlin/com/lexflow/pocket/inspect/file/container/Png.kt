package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.cursor
import com.lexflow.pocket.inspect.file.loose
import java.io.ByteArrayOutputStream
import java.util.zip.DataFormatException
import java.util.zip.Inflater

/** PNG 由一个个数据块组成。文字块可以在图像数据前面，也可以在后面，所以要一直看到结尾。 */
internal object Png {
    fun blocks(source: ByteSource): Sequence<Block> =
        sequence {
            yield(Block("PNGh", 0, 8))
            var at = 8L
            while (true) {
                val head = source.cursor(at, 8)
                val size = head.u32() + 12
                val block = Block(head.code(), at, size)
                yield(block)
                if (block.name == "IEND") return@sequence
                at = block.end
            }
        }

    fun read(source: ByteSource, into: Contents) =
        into.attempt {
            for (block in blocks(source)) {
                if (block.name !in WANTED) continue
                into.attempt {
                    val body = source.cursor(block.start + 8, block.size - 12)
                    when (block.name) {
                        "IHDR" -> into.size(body.u32().toInt(), body.u32().toInt())
                        "eXIf" -> Exif.read(body.take(), into)
                        "caBX" -> into.addStore(body.take(), listOf(block))
                        else -> text(block.name, body, into)
                    }
                }
            }
        }

    private fun text(kind: String, body: Cursor, into: Contents) {
        val name = body.untilZero().loose()
        val value =
            when (kind) {
                "tEXt" -> body.take()
                "zTXt" -> inflate(body.skip(1).take())
                else -> {
                    val packed = body.u8() == 1
                    body.skip(1).untilZero() // 语言
                    body.untilZero() // 译名
                    if (packed) inflate(body.take()) else body.take()
                }
            }.loose()
        if (name == "XML:com.adobe.xmp") Xmp.read(value, into) else into.add("PNG $kind", name, value)
    }

    /** 几 KB 就能解出几个 GB，所以只解开头一段，判断来源够用。 */
    private fun inflate(packed: ByteArray): ByteArray {
        val inflater = Inflater().apply { setInput(packed) }
        val out = ByteArrayOutputStream()
        val chunk = ByteArray(8 shl 10)
        try {
            while (!inflater.finished() && out.size() < LONGEST) {
                val count = inflater.inflate(chunk)
                if (count == 0) throw BadFile("压缩内容不完整")
                out.write(chunk, 0, count)
            }
        } catch (_: DataFormatException) {
            throw BadFile("压缩内容坏了")
        } finally {
            inflater.end()
        }
        return out.toByteArray()
    }

    private const val LONGEST = 1 shl 20
    private val WANTED = setOf("IHDR", "tEXt", "zTXt", "iTXt", "eXIf", "caBX")
}
