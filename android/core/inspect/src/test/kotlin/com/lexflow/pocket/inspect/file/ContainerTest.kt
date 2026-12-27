package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.file.Samples.IPTC_SPACE
import com.lexflow.pocket.inspect.file.Samples.TC260_SPACE
import com.lexflow.pocket.inspect.file.Samples.bytes
import com.lexflow.pocket.inspect.file.Samples.latin
import com.lexflow.pocket.inspect.file.Samples.read
import com.lexflow.pocket.inspect.file.Samples.xmp
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 每种格式里能写标识的地方都要读到。用国家标准的标识来试，读到了就会有 aigc-label 这张卡。 */
class ContainerTest {
    private val label = """{"Label":"1","ContentProducer":"测试","ProduceID":"p-1"}"""
    private val escaped = label.replace("\"", "&quot;")
    private val asElement = xmp("<TC260:AIGC>$escaped</TC260:AIGC>", TC260_SPACE)
    private val asAttribute = xmp("", "$TC260_SPACE TC260:AIGC=\"$escaped\"")

    private fun found(file: ByteArray, format: FileFormat, place: String) {
        val reading = read(file)
        assertEquals(format, reading.format)
        assertEquals(place, Verdict.DECLARED, reading.verdict)
        val details = reading.card("aigc-label").details
        assertEquals(listOf("写在：$place", "标签 Label：1（属于）", "生成方 ContentProducer：测试", "制作编号 ProduceID：p-1"), details)
    }

    @Test
    fun `JPEG 的 XMP、扩展 XMP、EXIF 和空闲段都读得到`() {
        found(Samples.jpeg(Samples.xmpSegment(asElement)), FileFormat.JPEG, "XMP")
        found(Samples.jpeg(Samples.xmpSegment(asAttribute)), FileFormat.JPEG, "XMP")
        val parts = asElement.toByteArray().toList().chunked(100).mapIndexed { i, part ->
            Samples.segment(0xE1, "http://ns.adobe.com/xmp/extension/\u0000".latin() + ByteArray(32) + bytes { writeInt(asElement.length); writeInt(i * 100); write(part.toByteArray()) })
        }
        found(Samples.jpeg(*parts.reversed().toTypedArray()), FileFormat.JPEG, "XMP")
        found(Samples.jpeg(Samples.segment(0xE5, "AIGC$label".toByteArray())), FileFormat.JPEG, "JPEG APP5 段")
        found(Samples.jpeg(Samples.exifSegment(0x010E to """{"AIGC":$label}""")), FileFormat.JPEG, "EXIF")
    }

    @Test
    fun `EXIF 的用户注释不管用哪种编码写都读得到`() {
        val wrapped = """{"AIGC":$label}"""
        val comments =
            listOf(
                "ASCII\u0000\u0000\u0000".latin() + wrapped.toByteArray(),
                "UNICODE\u0000".latin() + wrapped.toByteArray(Charsets.UTF_16LE),
                "UNICODE\u0000".latin() + wrapped.toByteArray(Charsets.UTF_16BE),
                wrapped.toByteArray(),
            )
        for (comment in comments) found(Samples.jpeg(Samples.exifSegment(0x9286 to comment)), FileFormat.JPEG, "EXIF")
    }

    @Test
    fun `PNG 的四种文字块和 EXIF 块都读得到`() {
        found(Samples.png(Samples.tEXt("AIGC", label)), FileFormat.PNG, "PNG tEXt")
        found(Samples.png(Samples.chunk("zTXt", "AIGC".latin() + byteArrayOf(0, 0) + Samples.deflate(label.toByteArray()))), FileFormat.PNG, "PNG zTXt")
        found(Samples.png(Samples.iTXt("AIGC", label)), FileFormat.PNG, "PNG iTXt")
        found(Samples.png(Samples.iTXt("AIGC", label, packed = true)), FileFormat.PNG, "PNG iTXt")
        found(Samples.png(Samples.iTXt("XML:com.adobe.xmp", asElement)), FileFormat.PNG, "XMP")
        found(Samples.png(Samples.chunk("eXIf", Samples.exif(0x9286 to """{"AIGC":$label}""".toByteArray()))), FileFormat.PNG, "EXIF")
    }

    @Test
    fun `GIF 的注释和 XMP 扩展都读得到`() {
        val head = "GIF89a".latin() + byteArrayOf(8, 0, 6, 0, 0, 0, 0)
        val image = byteArrayOf(0x2C, 0, 0, 0, 0, 8, 0, 6, 0, 0, 2, 1, 0, 0, 0x3B)
        val comment = byteArrayOf(0x21, 0xFE.toByte()) + label.toByteArray().let { byteArrayOf(it.size.toByte()) + it + 0 }
        val gif = read(head + comment + image)
        assertEquals("写在：GIF 注释", gif.card("aigc-label").details.first())
        assertEquals(8 to 6, gif.width to gif.height)
        // XMP 后面垫的 258 个字节，从 1、0xFF 一直降到 0、0，老软件一块块跳就能跳到结尾。
        val trailer = byteArrayOf(1) + ByteArray(256) { (255 - it).toByte() } + 0
        found(head + byteArrayOf(0x21, -1, 11) + "XMP DataXMP".latin() + asElement.toByteArray() + trailer + image, FileFormat.GIF, "XMP")
    }

    @Test
    fun `WebP、WAV 和 AVI 都读得到，还有宽高和时长`() {
        val size = Samples.riffChunk("VP8X", byteArrayOf(0, 0, 0, 0, 99, 0, 0, 49, 0, 0))
        found(Samples.riff("WEBP", size, Samples.riffChunk("XMP ", asElement.toByteArray())), FileFormat.WEBP, "XMP")
        assertEquals(100 to 50, read(Samples.riff("WEBP", size)).run { width to height })

        val format = Samples.riffChunk("fmt ", byteArrayOf(1, 0, 1, 0) + Samples.little(8000, 16000) + byteArrayOf(2, 0, 16, 0))
        val sound = Samples.riffChunk("data", ByteArray(8000))
        found(Samples.riff("WAVE", format, Samples.riffChunk("AIGC", label.toByteArray()), sound), FileFormat.WAV, "RIFF")
        found(Samples.riff("WAVE", format, sound, Samples.riffChunk("id3 ", Samples.id3(Samples.txxx("AIGC", label)))), FileFormat.WAV, "ID3")
        assertEquals(0.5, read(Samples.riff("WAVE", format, sound)).seconds!!, 0.001)

        val info = Samples.riffChunk("LIST", "INFO".latin() + Samples.riffChunk("AIGC", label.toByteArray() + 0))
        found(Samples.riff("AVI ", info), FileFormat.AVI, "RIFF INFO")
    }

    @Test
    fun `MP4 的几种元数据写法都读得到`() {
        found(Samples.mp4(Samples.box("udta", Samples.mdta("AIGC" to label))), FileFormat.MP4, "MP4 元数据")
        // 有的手机应用把 meta 直接放在 moov 下面，还有的不写名字，只写内容。
        found(Samples.mp4(Samples.mdta("AIGC" to label)), FileFormat.MP4, "MP4 元数据")
        val unnamed = Samples.box("ilst", Samples.box("©cmt", Samples.box("data", byteArrayOf(0, 0, 0, 1, 0, 0, 0, 0), label.toByteArray())))
        found(Samples.mp4(Samples.box("udta", Samples.box("meta", ByteArray(4), unnamed))), FileFormat.MP4, "MP4 元数据")
        val uuid = "be7acfcb97a942e89c71999491e3afac".hexToByteArray()
        found(Samples.mp4(more = arrayOf(Samples.box("uuid", uuid, asElement.toByteArray()))), FileFormat.MP4, "XMP")
        assertEquals(2.5, read(Samples.mp4()).seconds!!, 0.001)
    }

    @Test
    fun `HEIF 的条目里能找到 XMP 和 EXIF`() {
        val exif = bytes { writeInt(6); write("Exif\u0000\u0000".latin()) } + Samples.exif(0x9286 to """{"AIGC":$label}""".toByteArray())
        for ((kind, item, place) in listOf(Triple("mime", asElement.toByteArray(), "XMP"), Triple("Exif", exif, "EXIF"))) {
            val about = "application/rdf+xml\u0000".latin().takeIf { kind == "mime" } ?: ByteArray(0)
            val entry = Samples.box("infe", byteArrayOf(2, 0, 0, 0, 0, 7, 0, 0), kind.latin(), byteArrayOf(0), about)
            // 条目放在 idat 盒里，iloc 用第 1 版、第 1 种放法指过去。
            val place1 = Samples.box("iloc", byteArrayOf(1, 0, 0, 0, 0x44, 0, 0, 1, 0, 7, 0, 1, 0, 0, 0, 1), bytes { writeInt(0); writeInt(item.size) })
            val size = Samples.box("iprp", Samples.box("ipco", Samples.box("ispe", ByteArray(4), bytes { writeInt(640); writeInt(480) })))
            val file = Samples.box("ftyp", "heic".latin(), ByteArray(4)) + Samples.box("meta", ByteArray(4), Samples.box("iinf", byteArrayOf(0, 0, 0, 0, 0, 1), entry), place1, size, Samples.box("idat", item))
            found(file, FileFormat.HEIF, place)
            assertEquals(640 to 480, read(file).run { width to height })
        }
    }

    @Test
    fun `MP3 和 FLAC 的标签读得到，连着的两个 ID3 也都会看`() {
        found(Samples.mp3(Samples.txxx("AIGC", label)), FileFormat.MP3, "ID3")
        found(Samples.id3(Samples.frame("TSSE", byteArrayOf(0) + "Lavf".latin())) + Samples.mp3(Samples.txxx("AIGC", label)), FileFormat.MP3, "ID3")
        val wide = byteArrayOf(1) + "\uFEFFAIGC\u0000".toByteArray(Charsets.UTF_16LE) + "\uFEFF$label".toByteArray(Charsets.UTF_16LE)
        found(Samples.mp3(Samples.frame("TXXX", wide)), FileFormat.MP3, "ID3")

        val comment = "AIGC=$label".toByteArray()
        val body = Samples.little(4) + "test".latin() + Samples.little(1, comment.size) + comment
        val flac = "fLaC".latin() + byteArrayOf(0x84.toByte(), 0, 0, body.size.toByte()) + body
        found(flac, FileFormat.FLAC, "FLAC 注释")
        found(Samples.id3() + flac, FileFormat.FLAC, "FLAC 注释")
    }

    @Test
    fun `前缀随便起也认得，命名空间对了才算`() {
        val iptc = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
        val renamed = xmp("<a:DigitalSourceType rdf:resource=\"$iptc\"/>", IPTC_SPACE.replace("xmlns:Iptc4xmpExt", "xmlns:a"))
        assertEquals(Verdict.DECLARED, read(Samples.jpeg(Samples.xmpSegment(renamed))).verdict)
        val other = xmp("<a:DigitalSourceType>$iptc</a:DigitalSourceType>", "xmlns:a=\"http://example.com/\"")
        assertNull(read(Samples.jpeg(Samples.xmpSegment(other))).verdict)
    }

    @Test
    fun `不认识的格式不下结论，也说清楚`() {
        val reading = read("这是一段文字，不是图片".toByteArray())
        assertNull(reading.format)
        assertNull(reading.verdict)
        assertTrue(reading.card("no-mark").observation.contains("认不出这个文件的格式"))
        assertNull(read(ByteArray(0)).format)
    }
}
