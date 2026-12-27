package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.cursor
import com.lexflow.pocket.inspect.file.join
import com.lexflow.pocket.inspect.file.loose

/** JPEG 由一段段标记组成，元数据都在图像数据前面。 */
internal object Jpeg {
    private const val EXIF = "Exif\u0000\u0000"
    private const val XMP = "http://ns.adobe.com/xap/1.0/\u0000"
    private const val XMP_MORE = "http://ns.adobe.com/xmp/extension/\u0000"
    private const val PHOTOSHOP = "Photoshop 3.0\u0000"

    /** 段名用内容凭证规范里的叫法，核对按段算的哈希时要对得上。 */
    private val NAMES: Map<Int, String> =
        (0xC0..0xCF).associateWith { "SOF${it - 0xC0}" } +
            (0xD0..0xD7).associateWith { "RST${it - 0xD0}" } +
            (0xE0..0xEF).associateWith { "APP${it - 0xE0}" } +
            mapOf(0xC4 to "DHT", 0xCC to "DAC", 0xD8 to "SOI", 0xD9 to "EOI", 0xDA to "SOS", 0xDB to "DQT", 0xDD to "DRI", 0xFE to "COM")

    /** SOS 一直算到扫描结束，里面的重启标记再各列一段、只占两个字节，和官方工具的写法一样。 */
    fun blocks(source: ByteSource): Sequence<Block> =
        sequence {
            var at = 0L
            while (at < source.size) {
                val head = source.cursor(at, 2)
                if (head.u8() != 0xFF) throw BadFile("标记的位置不对")
                val code = head.u8()
                if (code == 0xFF) {
                    at++ // 标记前面可以垫任意个 0xFF
                    continue
                }
                val name = NAMES[code] ?: throw BadFile("不认识的标记")
                val body = at + 2 + if (code in 0xD0..0xD9) 0 else source.cursor(at + 2, 2).u16()
                val restarts = mutableListOf<Block>()
                val end = if (name == "SOS") nextMarker(source, body, restarts) else body
                yield(Block(name, at, end - at))
                yieldAll(restarts)
                if (name == "EOI") return@sequence
                at = end
            }
        }

    /** 图像数据没有写长度，只能找下一个标记。0xFF 后面是 0 或重启标记（D0 到 D7）的仍是图像数据。 */
    private fun nextMarker(source: ByteSource, from: Long, restarts: MutableList<Block>): Long {
        var at = from
        while (at + 1 < source.size) {
            val chunk = source.read(at, minOf(64L shl 10, source.size - at).toInt())
            for (i in 0 until chunk.size - 1) {
                val next = chunk[i + 1].toInt() and 0xFF
                if (chunk[i].toInt() != -1 || next == 0) continue
                if (next !in 0xD0..0xD7) return at + i
                restarts += Block(NAMES.getValue(next), at + i, 2)
                if (restarts.size > MOST_RESTARTS) throw BadFile("重启标记太多")
            }
            at += chunk.size - 1
        }
        return source.size
    }

    fun read(source: ByteSource, into: Contents) {
        val moreXmp = sortedMapOf<Long, ByteArray>()
        val jumbf = linkedMapOf<Int, Jumbf>()
        into.attempt {
            for (block in blocks(source).takeWhile { it.name != "SOS" }) {
                if (block.size <= 4) continue
                val body = source.cursor(block.start + 4, block.size - 4)
                into.attempt {
                    when {
                        block.name.startsWith("SOF") -> body.skip(1).u16().let { height -> into.size(body.u16(), height) }
                        block.name == "COM" -> into.add("JPEG 注释", "COM", body.take().loose())
                        body.eat(EXIF) -> Exif.read(body.take(), into)
                        body.eat(XMP) -> Xmp.read(body.take().loose(), into)
                        body.eat(XMP_MORE) -> moreXmp[body.skip(GUID + 4).u32()] = body.take()
                        body.eat(PHOTOSHOP) -> Iptc.read(body, into)
                        block.name == "APP11" && body.eat("JP") -> jumbf.getOrPut(body.u16()) { Jumbf(block.start) }.add(body, block)
                        block.name.startsWith("APP") -> stray(block.name, body.take().loose(), into)
                    }
                }
            }
        }
        if (moreXmp.isNotEmpty()) into.attempt { Xmp.read(moreXmp.values.join().loose(), into) }
        jumbf.values.forEach { into.addStore(it.bytes(), it.block()) }
    }

    /** 有的平台把国家标准的标识直接写进空闲的 APP 段，不套外壳。 */
    private fun stray(name: String, text: String, into: Contents) {
        val start = text.indexOf("AIGC")
        if (start >= 0) into.add("JPEG $name 段", "AIGC", text.substring(start))
    }

    private fun Cursor.eat(prefix: String): Boolean =
        (left >= prefix.length && prefix.indices.all { bytes[at + it].toInt() == prefix[it].code }).also { if (it) skip(prefix.length) }

    /** 一段最多 64 KB，放不下的盒子要拆进好几个 APP11，每一段都重复一遍 8 个字节的盒头。 */
    private class Jumbf(private val start: Long) {
        private val parts = sortedMapOf<Long, ByteArray>()
        private var end = start

        fun add(body: Cursor, block: Block) {
            val order = body.u32()
            parts[order] = if (parts.isEmpty()) body.take() else body.skip(8).take()
            end = block.end
        }

        fun bytes(): ByteArray = parts.values.join()

        fun block() = Block("C2PA", start, end - start)
    }

    private const val GUID = 32
    private const val MOST_RESTARTS = 200_000
}
