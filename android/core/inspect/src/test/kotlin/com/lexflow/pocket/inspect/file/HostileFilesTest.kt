package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.ArraySource
import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.CredentialSamples.Companion.cbor
import com.lexflow.pocket.inspect.file.CredentialSamples.Draft
import com.lexflow.pocket.inspect.file.Samples.bytes
import com.lexflow.pocket.inspect.file.Samples.latin
import com.lexflow.pocket.inspect.file.Samples.read
import com.lexflow.pocket.model.Verdict
import java.io.IOException
import java.time.Instant
import kotlin.random.Random
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 文件是别人发来的，什么样都可能有。坏文件只能读出「读不懂」，不能让应用崩掉、卡住或者占满内存。 */
class HostileFilesTest {
    private val credentials = CredentialSamples()
    private val label = """{"AIGC":{"Label":"1","ContentProducer":"测试"}}"""

    private val samples: Map<String, ByteArray> =
        mapOf(
            "JPEG 凭证" to credentials.jpeg(Draft(stampedAt = Instant.parse("2026-05-01T04:00:00Z"))),
            "PNG 凭证" to credentials.png(),
            "MP3 凭证" to credentials.mp3(),
            "MP4 凭证" to credentials.mp4 { mapOf("alg" to "sha256", "exclusions" to listOf(mapOf("xpath" to "/uuid")), "hash" to ByteArray(32)) },
            "JPEG EXIF" to Samples.jpeg(Samples.exifSegment(0x010F to "测试厂商", 0x9286 to label.toByteArray(), 0x829A to 1)),
            "PNG 文字" to Samples.png(Samples.tEXt("AIGC", label), Samples.iTXt("AIGC", label, packed = true)),
            "MP4 元数据" to Samples.mp4(Samples.box("udta", Samples.mdta("AIGC" to label))),
            "WAV" to Samples.riff("WAVE", Samples.riffChunk("AIGC", label.toByteArray()), Samples.riffChunk("data", ByteArray(200))),
            "MP3" to Samples.mp3(Samples.txxx("AIGC", label)),
            "HEIC" to Samples.heicExif(0x010F to "测试厂商", 0x9286 to label.toByteArray()),
            "HEIC 网址" to Samples.heic("mime", Samples.xmp("<TC260:AIGC>$label</TC260:AIGC>", Samples.TC260_SPACE).toByteArray()),
            "GIF" to "GIF89a".latin() + byteArrayOf(8, 0, 6, 0, 0, 0, 0, 0x21, 0xFE.toByte(), 3, 65, 66, 67, 0, 0x3B),
            "FLAC" to "fLaC".latin() + byteArrayOf(0x84.toByte(), 0, 0, 12) + Samples.little(0, 1, 0),
        )

    @Test(timeout = 120_000)
    fun `每种文件随便截断、随便改字节，都能很快读完，不抛异常`() {
        val random = Random(20261227)
        for ((name, file) in samples) {
            assertNotNull(name, read(file).format)
            repeat(ROUNDS) { round ->
                val broken = if (round % 3 == 0) file.copyOf(random.nextInt(file.size)) else file.copyOf()
                if (broken.isNotEmpty()) repeat(random.nextInt(1, 6)) { broken[random.nextInt(broken.size)] = EDGES.random(random) ?: random.nextInt().toByte() }
                val began = System.nanoTime()
                // read 里面不接 BadFile 以外的错，这里一抛就会带着编号失败，方便重现。
                runCatching { credentials.read(broken) }.onFailure { throw AssertionError("$name 第 $round 次改动让解析出错", it) }
                val used = (System.nanoTime() - began) / 1_000_000
                assertTrue("$name 第 $round 次用了 $used 毫秒", used < SLOWEST)
            }
        }
    }

    @Test
    fun `写着自己有几个GB的块，不会照着去要内存`() {
        val huge = bytes { writeInt(Int.MAX_VALUE) }
        assertNull(read("\u0089PNG\r\n\u001A\n".latin() + huge + "iTXt".latin()).verdict)
        assertNull(read(Samples.mp4().copyOf(20) + huge + "moov".latin() + ByteArray(20)).verdict)
        assertNull(read("ID3\u0004\u0000\u0000".latin() + byteArrayOf(127, 127, 127, 127) + "TXXX".latin() + ByteArray(20)).verdict)
        val greedy = Samples.png(Samples.chunk("caBX", CredentialSamples.superbox("c2pa", "c2pa", CredentialSamples.box("cbor", byteArrayOf(0x9A.toByte(), 127, -1, -1, -1)))))
        assertNull(read(greedy).verdict)
    }

    @Test(timeout = 20_000)
    fun `条目和截数写成几十亿，马上就停，不会占内存也不会空转`() {
        fun places(vararg numbers: Int) = Samples.heic("Exif", ByteArray(4), Samples.box("iloc", bytes { numbers.forEach { writeShort(it) } }, ByteArray(64)))
        for (count in listOf(0x8000, 0x7FFF, 0xFFFF)) assertNull(read(places(0x0200, 0, 0x4400, count, 0xFFFF)).verdict)
        assertNull("每一截都不占地方", read(places(0x0100, 0, 0, 1, 7, 1, 0, 0xFFFF)).verdict)
        assertNull("每一截都不占地方，条目还特别多", read(Samples.heic("Exif", ByteArray(4), Samples.box("iloc", byteArrayOf(0, 0, 0, 0, 0, 0, -1, -1), ByteArray(1_000_000) { -1 }))).verdict)
    }

    @Test
    fun `注释只有七个字节，编码写了一半，照着原样读`() {
        for (short in listOf("UNICODE", "ASCII\u0000A")) assertNull(read(Samples.jpeg(Samples.exifSegment(0x9286 to short.toByteArray()))).verdict)
    }

    @Test(timeout = 20_000)
    fun `一层套一层都写着有几百万项的凭证，不会按写明的个数占内存`() {
        val greedy = (1..30).map { byteArrayOf(0x9A.toByte()) + bytes { writeInt(12_000_000) } }.reduce(ByteArray::plus) + ByteArray(12_100_000)
        val store = CredentialSamples.store(listOf(CredentialSamples.superbox("c2ma", "urn:x", CredentialSamples.superbox("c2cl", "c2pa.claim.v2", CredentialSamples.box("cbor", greedy)))))
        assertNull(read(Samples.png(Samples.chunk("caBX", store))).verdict)
    }

    @Test(timeout = 20_000)
    fun `三百万个转义符号也很快读完`() {
        assertNull(read(Samples.png(Samples.iTXt("XML:com.adobe.xmp", Samples.xmp("<dc:title>${"&".repeat(3_000_000)}</dc:title>"), packed = true))).verdict)
    }

    @Test
    fun `压得很小、解开极大的文字块，解到上限就停`() {
        val bomb = Samples.iTXt("Comment", " ".repeat(60_000_000), packed = true)
        assertTrue(bomb.size < 1_000_000)
        assertNull(read(Samples.png(bomb)).verdict)
    }

    @Test
    fun `一层套一层没有尽头的结构，到了上限就不往下看`() {
        var nested = Samples.box("jumb", ByteArray(0))
        repeat(3000) { nested = Samples.box("jumb", nested) }
        assertNull(read(Samples.png(Samples.chunk("caBX", nested))).verdict)
        var list: Any? = null
        repeat(3000) { list = listOf(list) }
        val store = CredentialSamples.store(listOf(CredentialSamples.superbox("c2ma", "urn:x", CredentialSamples.superbox("c2cl", "c2pa.claim.v2", CredentialSamples.box("cbor", cbor(list))))))
        assertNull(read(Samples.png(Samples.chunk("caBX", store))).verdict)
        assertNull(read(Samples.jpeg(Samples.xmpSegment("<a>".repeat(10_000)))).verdict)
    }

    @Test
    fun `读到一半文件没了，凭证只能当作没核对完的线索`() {
        val file = credentials.jpeg()
        val lost =
            object : ByteSource by ArraySource(file) {
                override fun read(offset: Long, length: Int): ByteArray = if (offset > 100) throw IOException("文件已经不在了") else ArraySource(file).read(offset, length)
            }
        val reading = FileMarks.read(lost, original = true)
        assertEquals(FileFormat.JPEG, reading.format)
        assertEquals(Verdict.CLUES, reading.verdict)
        assertTrue(reading.card("credential").support.contains("不能当作核对过"))
    }

    private companion object {
        const val ROUNDS = 1000
        const val SLOWEST = 2000

        /** 长度和个数最容易在这几个值上出错。空表示随便取一个。 */
        val EDGES = listOf<Byte?>(0, 1, 0x7F, -1, -128, null, null, null)
    }
}
