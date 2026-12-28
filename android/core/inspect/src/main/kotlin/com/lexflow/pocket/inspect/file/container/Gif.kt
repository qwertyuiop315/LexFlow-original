package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.cursor
import com.lexflow.pocket.inspect.file.join
import com.lexflow.pocket.inspect.file.loose

/** GIF：文件头、画布信息，后面是一串图像块和扩展块。文字在注释块和应用扩展块里。 */
internal object Gif {
    /** 块名用内容凭证规范里的叫法：标记的十六进制。 */
    fun blocks(source: ByteSource): Sequence<Block> =
        sequence {
            yield(Block(source.cursor(0, 6).code(6), 0, 6))
            var at = 13 + colors(source, 10)
            yield(Block("LSD", 6, at - 6))
            while (true) {
                val start = at
                when (source.cursor(at, 1).u8()) {
                    0x3B -> return@sequence yield(Block("3B", at, 1))
                    0x2C -> {
                        at += 10 + colors(source, at + 9)
                        yield(Block("2C", start, at - start))
                        val data = at
                        at = skipChain(source, at + 1)
                        yield(Block("TBID", data, at - data))
                    }
                    0x21 -> {
                        val label = source.cursor(at + 1, 1).u8()
                        at = skipChain(source, at + 2)
                        yield(Block("21%02X".format(label), start, at - start))
                    }
                    else -> throw BadFile("不认识的块")
                }
            }
        }

    /** 标志位说有色表时，色表占的字节数。 */
    private fun colors(source: ByteSource, flagsAt: Long): Long {
        val flags = source.cursor(flagsAt, 1).u8()
        return if (flags and 0x80 == 0) 0 else 3L shl (flags and 7) + 1
    }

    /** 数据拆成最长 255 字节的小块，每块前面写着长度，长度为 0 表示结束。 */
    private fun skipChain(source: ByteSource, from: Long): Long {
        var at = from
        while (true) {
            val size = source.cursor(at, 1).u8()
            at += 1 + size
            if (size == 0) return at
        }
    }

    fun read(source: ByteSource, into: Contents) =
        into.attempt {
            source.cursor(6, 4).apply { little = true }.let { into.size(it.u16(), it.u16()) }
            for (block in blocks(source)) {
                when (block.name) {
                    "21FE" -> into.add("GIF 注释", "Comment", chain(source, block, 2).loose())
                    "21FF" -> extension(source, block, into)
                }
            }
        }

    private fun extension(source: ByteSource, block: Block, into: Contents) {
        val app = source.cursor(block.start + 3, 11).code(11)
        when {
            // XMP 不拆小块，整段写在后面，再垫 258 个字节让老软件能跳过去。
            app == "XMP DataXMP" -> Xmp.read(source.cursor(block.start + 14, block.size - 14 - 258).take().loose(), into)
            app.startsWith("C2PA_GIF") -> into.addStore(chain(source, block, 14), listOf(block))
        }
    }

    private fun chain(source: ByteSource, block: Block, skip: Int): ByteArray {
        val body = source.cursor(block.start + skip, block.size - skip)
        return generateSequence { body.u8().takeIf { it > 0 }?.let(body::take) }.toList().join()
    }
}
