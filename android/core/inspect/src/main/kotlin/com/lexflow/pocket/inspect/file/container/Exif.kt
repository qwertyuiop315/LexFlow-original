package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.loose

/** EXIF 用的是 TIFF 的目录结构。只取和来源有关的几项，拍摄地点只记「有」，不读坐标。 */
internal object Exif {
    const val PLACE = "EXIF"

    private const val SUB_DIRECTORY = 0x8769
    private const val GPS_DIRECTORY = 0x8825

    /** 名字按 CIPA DC-008（EXIF 标准）的写法。 */
    private val NAMES =
        mapOf(
            0x010D to "DocumentName",
            0x010E to "ImageDescription",
            0x010F to "Make",
            0x0110 to "Model",
            0x0131 to "Software",
            0x013B to "Artist",
            0x8298 to "Copyright",
            0x829A to "ExposureTime",
            0x829D to "FNumber",
            0x8827 to "ISO",
            0x9003 to "DateTimeOriginal",
            0x9286 to "UserComment",
            0x920A to "FocalLength",
            0xA433 to "LensMake",
            0xA434 to "LensModel",
        )

    fun read(bytes: ByteArray, into: Contents) {
        val tiff = Cursor(if (String(bytes, 0, minOf(6, bytes.size), Charsets.ISO_8859_1) == "Exif\u0000\u0000") bytes.copyOfRange(6, bytes.size) else bytes)
        when (tiff.code(2)) {
            "II" -> tiff.little = true
            "MM" -> Unit
            else -> throw BadFile("不是 EXIF")
        }
        directory(tiff, tiff.skip(2).u32(), into)?.let { directory(tiff, it, into) }
    }

    /** 读一个目录，返回里面指向的 EXIF 子目录。只往下走一层，目录互相指着也不会绕圈。 */
    private fun directory(tiff: Cursor, offset: Long, into: Contents): Long? {
        val entries = tiff.from(offset)
        var deeper: Long? = null
        repeat(entries.u16()) {
            val tag = entries.u16()
            val type = entries.u16()
            val count = entries.u32()
            val value = entries.take(4)
            into.attempt {
                when (tag) {
                    SUB_DIRECTORY -> deeper = Cursor(value, little = tiff.little).u32()
                    GPS_DIRECTORY -> into.addLocation(PLACE)
                    in NAMES -> into.add(PLACE, NAMES.getValue(tag), value(tiff, type, count, value))
                }
            }
        }
        return deeper
    }

    /** 四个字节放得下就直接写在目录里，放不下才写位置。 */
    private fun value(tiff: Cursor, type: Int, count: Long, inline: ByteArray): String {
        val unit = SIZES[type] ?: throw BadFile("不认识的类型")
        val size = count * unit
        if (size > tiff.end) throw BadFile("写明的长度超出了这一段")
        val body = if (size <= 4) Cursor(inline, little = tiff.little) else tiff.from(Cursor(inline, little = tiff.little).u32())
        return when (type) {
            3, 4 -> body.number(unit).toString()
            5, 10 -> "${body.u32()}/${body.u32()}"
            else -> text(body.take(size.toInt()), tiff.little)
        }
    }

    /** UserComment 前 8 个字节写着编码，也有工具不写，直接放文字。 */
    private fun text(bytes: ByteArray, little: Boolean): String {
        if (bytes.size < 8) return bytes.loose().trimEnd('\u0000')
        val head = String(bytes, 0, 8, Charsets.ISO_8859_1)
        return when {
            head.startsWith("UNICODE") -> utf16(bytes.copyOfRange(8, bytes.size), little)
            head.startsWith("ASCII\u0000") || head == "\u0000".repeat(8) -> bytes.copyOfRange(8, bytes.size).loose()
            else -> bytes.loose()
        }.trimEnd('\u0000')
    }

    /** 标准没说清楚字节顺序，各家写法不一。英文和标点的高位是 0，看 0 落在哪一边就知道。 */
    private fun utf16(bytes: ByteArray, little: Boolean): String {
        val zeros = bytes.indices.filter { bytes[it].toInt() == 0 }.groupingBy { it % 2 }.eachCount()
        val (even, odd) = (zeros[0] ?: 0) to (zeros[1] ?: 0)
        return String(bytes, if (even == odd && little || odd > even) Charsets.UTF_16LE else Charsets.UTF_16BE)
    }

    private fun Cursor.from(offset: Long): Cursor {
        if (offset > end) throw BadFile("位置超出了这一段")
        return Cursor(bytes, offset.toInt(), end, little)
    }

    private val SIZES = mapOf(1 to 1, 2 to 1, 3 to 2, 4 to 4, 5 to 8, 7 to 1, 10 to 8)
}
