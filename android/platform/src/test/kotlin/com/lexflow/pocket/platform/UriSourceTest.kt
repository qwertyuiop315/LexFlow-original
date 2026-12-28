package com.lexflow.pocket.platform

import android.content.ContentProvider
import android.content.ContentValues
import android.content.res.AssetFileDescriptor
import android.database.Cursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.platform.inspect.Specimen
import com.lexflow.pocket.platform.reading.UnreadableMedia
import com.lexflow.pocket.platform.reading.UriSource
import com.lexflow.pocket.platform.reading.openStream
import java.io.EOFException
import java.io.File
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.Robolectric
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

    /** 有的应用把很多图片存在一个大文件里，分享时只给其中一段。 */
    class Packed : ContentProvider() {
        override fun onCreate() = true

        override fun openAssetFile(uri: Uri, mode: String): AssetFileDescriptor {
            val whole = ParcelFileDescriptor.open(File(checkNotNull(uri.path)), ParcelFileDescriptor.MODE_READ_ONLY)
            return AssetFileDescriptor(whole, 100, 50)
        }

        override fun query(uri: Uri, projection: Array<String>?, selection: String?, args: Array<String>?, order: String?): Cursor? = null

        override fun getType(uri: Uri) = "image/jpeg"

        override fun insert(uri: Uri, values: ContentValues?): Uri? = null

        override fun delete(uri: Uri, selection: String?, args: Array<String>?) = 0

        override fun update(uri: Uri, values: ContentValues?, selection: String?, args: Array<String>?) = 0
    }

    @Test
    fun `给的是大文件里的一段，只读那一段`() {
        Robolectric.buildContentProvider(Packed::class.java).create("com.example.packed")
        val file = folder.newFile().apply { writeBytes(ByteArray(1000) { it.toByte() }) }
        UriSource(resolver, Uri.parse("content://com.example.packed${file.path}")).use { source ->
            assertEquals(50L, source.size)
            assertArrayEquals(ByteArray(3) { (100 + it).toByte() }, source.read(0, 3))
            assertThrows("不能读到旁边别的文件里去", EOFException::class.java) { source.read(48, 3) }
        }
    }

    /** 别的应用提供的内容，问什么都出错。 */
    class Rude : ContentProvider() {
        override fun onCreate() = true

        override fun query(uri: Uri, projection: Array<String>?, selection: String?, args: Array<String>?, order: String?): Cursor = error("不给看")

        override fun getType(uri: Uri): String = error("不告诉你")

        override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor = throw UnsupportedOperationException("打不开")

        override fun insert(uri: Uri, values: ContentValues?): Uri? = null

        override fun delete(uri: Uri, selection: String?, args: Array<String>?) = 0

        override fun update(uri: Uri, values: ContentValues?, selection: String?, args: Array<String>?) = 0
    }

    @Test
    fun `别的应用给的内容怎么出错，都只说读不到，不跟着闪退`() {
        Robolectric.buildContentProvider(Rude::class.java).create("com.example.rude")
        val photo = Uri.parse("content://com.example.rude/photo.jpg")
        assertThrows(UnreadableMedia::class.java) { UriSource(resolver, photo) }
        assertThrows(UnreadableMedia::class.java) { openStream(resolver, photo) }
        assertEquals("问不出类型就看扩展名", Media.IMAGE, Specimen.file(resolver, photo, Arrival.SHARED).media)
    }

    @Test
    fun `文件不在了，用人话说明`() {
        val error = assertThrows(UnreadableMedia::class.java) { UriSource(resolver, Uri.fromFile(folder.root.resolve("missing"))) }
        assertEquals("读不到这个文件，可能已经被删除，或者对方没有允许读取", error.message)
    }
}
