package com.lexflow.pocket.platform

import android.net.Uri
import com.lexflow.pocket.platform.reading.UnreadableMedia
import com.lexflow.pocket.platform.reading.UriSource
import java.io.EOFException
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment

@RunWith(RobolectricTestRunner::class)
class UriSourceTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val resolver = RuntimeEnvironment.getApplication().contentResolver

    @Test
    fun `按位置读出来的和文件里的一样`() {
        val file = folder.newFile().apply { writeBytes(ByteArray(1000) { it.toByte() }) }
        UriSource(resolver, Uri.fromFile(file)).use { source ->
            assertEquals(1000L, source.size)
            assertArrayEquals(ByteArray(20) { (980 + it).toByte() }, source.read(980, 20))
            assertArrayEquals(ByteArray(3) { it.toByte() }, source.read(0, 3))
        }
    }

    @Test
    fun `文件里写的长度比实际大，直接说不完整，不先占内存`() {
        val file = folder.newFile().apply { writeBytes(ByteArray(10)) }
        UriSource(resolver, Uri.fromFile(file)).use { source ->
            listOf(0L to Int.MAX_VALUE, 5L to 6, -1L to 1, 0L to -1, Long.MAX_VALUE to 1).forEach { (offset, length) ->
                assertThrows("$offset $length", EOFException::class.java) { source.read(offset, length) }
            }
        }
    }

    @Test
    fun `文件不在了，用人话说明`() {
        val error = assertThrows(UnreadableMedia::class.java) { UriSource(resolver, Uri.fromFile(folder.root.resolve("missing"))) }
        assertEquals("读不到这个文件，可能已经被删除，或者对方没有允许读取", error.message)
    }
}
