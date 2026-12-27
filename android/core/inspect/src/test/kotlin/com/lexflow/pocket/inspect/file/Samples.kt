package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.ArraySource
import com.lexflow.pocket.inspect.file.c2pa.TrustLists
import com.lexflow.pocket.model.EvidenceCard
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.time.Instant
import java.util.zip.CRC32
import java.util.zip.Deflater

/** 测试用的小文件，都在这里一个字节一个字节拼出来，不用任何现成的图片和视频。 */
internal object Samples {
    val NOW: Instant = Instant.parse("2026-12-27T00:00:00Z")

    fun read(file: ByteArray, original: Boolean = true): FileReading = FileMarks.read(ArraySource(file), original, TrustLists.OFFICIAL, NOW)

    fun bytes(write: DataOutputStream.() -> Unit): ByteArray = ByteArrayOutputStream().also { DataOutputStream(it).write() }.toByteArray()

    fun String.latin() = toByteArray(Charsets.ISO_8859_1)

    // JPEG

    fun segment(marker: Int, body: ByteArray): ByteArray =
        bytes {
            writeByte(0xFF)
            writeByte(marker)
            writeShort(body.size + 2)
            write(body)
        }

    private val JPEG_HEAD = byteArrayOf(0xFF.toByte(), 0xD8.toByte())
    private val JPEG_TAIL =
        segment(0xC0, byteArrayOf(8, 0, 6, 0, 8, 1, 1, 0x11, 0)) + segment(0xDA, byteArrayOf(1, 1, 0, 0, 63, 0)) + byteArrayOf(1, 2, 3, 0xFF.toByte(), 0, 4, 0xFF.toByte(), 0xD9.toByte())

    fun jpeg(vararg segments: ByteArray): ByteArray = JPEG_HEAD + segments.fold(ByteArray(0), ByteArray::plus) + JPEG_TAIL

    fun xmpSegment(xmp: String) = segment(0xE1, "http://ns.adobe.com/xap/1.0/\u0000".latin() + xmp.toByteArray())

    fun exifSegment(vararg tags: Pair<Int, Any>) = segment(0xE1, "Exif\u0000\u0000".latin() + exif(*tags))

    // PNG

    fun chunk(name: String, body: ByteArray): ByteArray =
        bytes {
            writeInt(body.size)
            write(name.latin())
            write(body)
            writeInt(CRC32().apply { update(name.latin() + body) }.value.toInt())
        }

    private val PNG_HEAD = "\u0089PNG\r\n\u001A\n".latin()

    fun png(vararg chunks: ByteArray): ByteArray =
        PNG_HEAD + chunk("IHDR", bytes { writeInt(8); writeInt(6); write(byteArrayOf(8, 0, 0, 0, 0)) }) + chunks.fold(ByteArray(0), ByteArray::plus) +
            chunk("IDAT", deflate(ByteArray(54))) + chunk("IEND", ByteArray(0))

    fun tEXt(name: String, value: String) = chunk("tEXt", name.latin() + 0 + value.toByteArray())

    fun iTXt(name: String, value: String, packed: Boolean = false) =
        chunk("iTXt", name.latin() + byteArrayOf(0, if (packed) 1 else 0, 0, 0, 0) + value.toByteArray().let { if (packed) deflate(it) else it })

    fun deflate(body: ByteArray): ByteArray {
        val out = ByteArray(body.size / 500 + body.size + 64)
        val deflater = Deflater().apply { setInput(body); finish() }
        return out.copyOf(deflater.deflate(out)).also { deflater.end() }
    }

    // RIFF

    fun riffChunk(name: String, body: ByteArray): ByteArray =
        ByteBuffer.allocate(8 + body.size + body.size % 2).order(ByteOrder.LITTLE_ENDIAN).put(name.latin()).putInt(body.size).put(body).array()

    fun riff(kind: String, vararg chunks: ByteArray): ByteArray = riffChunk("RIFF", kind.latin() + chunks.fold(ByteArray(0), ByteArray::plus))

    fun little(vararg values: Int): ByteArray = ByteBuffer.allocate(values.size * 4).order(ByteOrder.LITTLE_ENDIAN).also { values.forEach(it::putInt) }.array()

    // MP4

    fun box(type: String, vararg parts: ByteArray): ByteArray =
        parts.fold(ByteArray(0), ByteArray::plus).let { body -> bytes { writeInt(body.size + 8); write(type.latin()); write(body) } }

    fun mp4(moov: ByteArray = ByteArray(0), vararg more: ByteArray): ByteArray =
        box("ftyp", "isom".latin(), ByteArray(4), "isom".latin()) + more.fold(ByteArray(0), ByteArray::plus) +
            box("moov", box("mvhd", bytes { write(ByteArray(12)); writeInt(1000); writeInt(2500); write(ByteArray(80)) }), moov) + box("mdat", ByteArray(4096) { it.toByte() })

    /** 一张只有元数据的 HEIC：[item] 放在 idat 盒里，[places] 是 iloc 盒，写着去哪里找。 */
    fun heic(kind: String, item: ByteArray, places: ByteArray = box("iloc", byteArrayOf(1, 0, 0, 0, 0x44, 0, 0, 1, 0, 7, 0, 1, 0, 0, 0, 1), bytes { writeInt(0); writeInt(item.size) })): ByteArray {
        val about = "application/rdf+xml\u0000".latin().takeIf { kind == "mime" } ?: ByteArray(0)
        val entry = box("infe", byteArrayOf(2, 0, 0, 0, 0, 7, 0, 0), kind.latin(), byteArrayOf(0), about)
        val size = box("iprp", box("ipco", box("ispe", ByteArray(4), bytes { writeInt(640); writeInt(480) })))
        return box("ftyp", "heic".latin(), ByteArray(4)) + box("meta", ByteArray(4), box("iinf", byteArrayOf(0, 0, 0, 0, 0, 1), entry), places, size, box("idat", item))
    }

    fun heicExif(vararg tags: Pair<Int, Any>): ByteArray = heic("Exif", bytes { writeInt(6); write("Exif\u0000\u0000".latin()) } + exif(*tags))

    /** 视频元数据的写法：`keys` 里登记名字，`ilst` 里按编号放值。 */
    fun mdta(vararg entries: Pair<String, String>): ByteArray =
        box(
            "meta",
            ByteArray(4),
            box("hdlr", ByteArray(8), "mdta".latin(), ByteArray(13)),
            box("keys", bytes { writeInt(0); writeInt(entries.size); entries.forEach { (name, _) -> writeInt(name.length + 8); write("mdta".latin()); write(name.latin()) } }),
            box("ilst", *entries.mapIndexed { i, (_, value) -> bytes { val data = value.toByteArray(); writeInt(data.size + 24); writeInt(i + 1); writeInt(data.size + 16); write("data".latin()); writeInt(1); writeInt(0); write(data) } }.toTypedArray()),
        )

    // MP3

    fun frame(name: String, body: ByteArray): ByteArray = bytes { write(name.latin()); writeInt(body.size); writeShort(0); write(body) }

    fun id3(vararg frames: ByteArray): ByteArray {
        val body = frames.fold(ByteArray(0), ByteArray::plus)
        val size = body.size
        return "ID3".latin() + byteArrayOf(3, 0, 0) + byteArrayOf((size shr 21).toByte(), (size shr 14 and 0x7F).toByte(), (size shr 7 and 0x7F).toByte(), (size and 0x7F).toByte()) + body
    }

    fun mp3(vararg frames: ByteArray): ByteArray = id3(*frames) + byteArrayOf(-1, -5, 0x90.toByte(), 0) + ByteArray(400)

    fun txxx(name: String, value: String) = frame("TXXX", byteArrayOf(3) + name.toByteArray() + 0 + value.toByteArray())

    // 说明文字

    /** 小端 TIFF，只有一个目录。值是文字、整数或者原始字节。 */
    fun exif(vararg tags: Pair<Int, Any>): ByteArray {
        val start = 8 + 2 + tags.size * 12 + 4
        val extra = ByteArrayOutputStream()
        val directory = ByteBuffer.allocate(start).order(ByteOrder.LITTLE_ENDIAN).put("II".latin()).putShort(42).putInt(8).putShort(tags.size.toShort())
        for ((tag, value) in tags.sortedBy { it.first }) {
            directory.putShort(tag.toShort())
            when (value) {
                is Int -> directory.putShort(4).putInt(1).putInt(value)
                else -> {
                    val body = if (value is String) value.toByteArray() + 0 else value as ByteArray
                    directory.putShort(if (value is String) 2 else 7).putInt(body.size)
                    if (body.size <= 4) directory.put(body.copyOf(4)) else directory.putInt(start + extra.size()).also { extra.write(body) }
                }
            }
        }
        return directory.putInt(0).array() + extra.toByteArray()
    }

    fun xmp(properties: String, spaces: String = "") =
        """<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" $spaces>$properties</rdf:Description></rdf:RDF></x:xmpmeta>"""

    const val IPTC_SPACE = "xmlns:Iptc4xmpExt=\"http://iptc.org/std/Iptc4xmpExt/2008-02-29/\""
    const val TC260_SPACE = "xmlns:TC260=\"http://www.tc260.org.cn/ns/AIGC/1.0/\""
}

internal fun FileReading.card(id: String): EvidenceCard = cards.singleOrNull { it.id == id } ?: throw AssertionError("没有 $id 这张卡，只有 ${cards.map { it.id }}")
