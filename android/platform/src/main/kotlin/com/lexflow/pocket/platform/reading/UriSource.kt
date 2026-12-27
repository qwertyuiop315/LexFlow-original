package com.lexflow.pocket.platform.reading

import android.content.ContentResolver
import android.net.Uri
import android.os.ParcelFileDescriptor
import com.lexflow.pocket.inspect.ByteSource
import java.io.Closeable
import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer

/** 文件、视频或录音读不了时的说明，直接给用户看。 */
class UnreadableMedia(message: String, cause: Throwable? = null) : IOException(message, cause)

/** 按位置读一个 Uri 指向的文件，用完要关。几百 MB 的视频也只读用得到的几段。 */
class UriSource(resolver: ContentResolver, uri: Uri) : ByteSource, Closeable {
    private val stream = ParcelFileDescriptor.AutoCloseInputStream(openFile(resolver, uri))
    override val size: Long = stream.channel.size()

    override fun read(offset: Long, length: Int): ByteArray {
        // 文件里写的长度不可信，先和实际大小比，再分配内存。
        if (offset < 0 || length < 0 || offset > size - length) throw EOFException("文件不完整")
        val content = ByteBuffer.allocate(length)
        while (content.hasRemaining()) {
            if (stream.channel.read(content, offset + content.position()) < 0) throw EOFException("文件不完整")
        }
        return content.array()
    }

    override fun close() = stream.close()
}

/** 从头到尾读一遍的，不用能跳着读。 */
fun openStream(resolver: ContentResolver, uri: Uri): InputStream = fromOther { resolver.openInputStream(uri) }

/** 内容是别的应用提供的，它那边出什么错都会原样抛过来。一律当作读不到，不能跟着闪退。 */
private fun <T> fromOther(open: () -> T?): T =
    try {
        open()
    } catch (e: IOException) {
        throw UnreadableMedia(GONE, e)
    } catch (e: RuntimeException) {
        throw UnreadableMedia(GONE, e)
    } ?: throw UnreadableMedia(GONE)

/** 只打开手机里的文件。系统的播放器还认网址，直接把 Uri 交给它，别的应用就能让 LexFlow 去联网。 */
internal fun openFile(resolver: ContentResolver, uri: Uri): ParcelFileDescriptor {
    val file = fromOther { resolver.openFileDescriptor(uri, "r") }
    // 网盘一类的应用给的是边下边读的管道，不能跳着读。
    if (file.statSize < 0) {
        file.close()
        throw UnreadableMedia("这个文件还没有存到手机里，请先保存再打开")
    }
    return file
}

private const val GONE = "读不到这个文件，可能已经被删除，或者对方没有允许读取"
