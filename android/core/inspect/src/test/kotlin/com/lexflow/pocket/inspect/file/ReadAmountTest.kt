package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.Samples.bytes
import com.lexflow.pocket.inspect.file.Samples.latin
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Test

/** 视频很大，标识只占一点点。没有内容凭证时不该把整个文件读一遍，这里守住实际读走的字节数。 */
class ReadAmountTest {
    /** 开头和结尾是真的，中间的画面数据全是 0，不占内存。每次读都记账。 */
    private class LongVideo(private val head: ByteArray, blank: Long, private val tail: ByteArray) : ByteSource {
        private val tailAt = head.size + blank
        override val size = tailAt + tail.size
        var taken = 0L
            private set

        override fun read(offset: Long, length: Int): ByteArray {
            taken += length
            return ByteArray(length) { i ->
                val at = offset + i
                if (at < head.size) head[at.toInt()] else if (at < tailAt) 0 else tail[(at - tailAt).toInt()]
            }
        }
    }

    @Test
    fun `没有凭证的 100 MB 视频，只读说明部分就找到了末尾的标识`() {
        val frames = 100L shl 20
        // 手机录的视频就是这样排的：画面数据在前，说明部分在最后。
        val head = Samples.box("ftyp", "isom".latin(), ByteArray(4), "isom".latin()) + bytes { writeInt(frames.toInt() + 8); write("mdat".latin()) }
        val tail = Samples.box("moov", Samples.box("udta", Samples.mdta("AIGC" to """{"Label":"1","ContentProducer":"测试"}""")))
        val video = LongVideo(head, frames, tail)
        val reading = FileMarks.read(video, original = true)
        assertEquals(Verdict.DECLARED, reading.verdict)
        assertEquals(TAKEN, video.taken)
    }

    private companion object {
        /** 说明文档里写着这个数，改了读法让它变多变少，两边要一起改。 */
        const val TAKEN = 168L
    }
}
