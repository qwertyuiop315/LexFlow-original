package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.cursor
import com.lexflow.pocket.inspect.file.loose

/** FLAC 开头是一串元数据块：第 0 种是音频信息，第 4 种是 `名字=内容` 形式的文字。 */
internal object Flac {
    fun read(source: ByteSource, start: Long, into: Contents) =
        into.attempt {
            var at = start + 4
            do {
                val head = source.cursor(at, 4)
                val kind = head.u8()
                val size = head.number(3)
                into.attempt {
                    when (kind and 0x7F) {
                        0 -> streamInfo(source.cursor(at + 4, size), into)
                        4 -> comments(source.cursor(at + 4, size).apply { little = true }, into)
                    }
                }
                at += 4 + size
            } while (kind and 0x80 == 0) // 最高位是 1，表示最后一块
        }

    private fun streamInfo(body: Cursor, into: Contents) {
        val packed = body.skip(10).u64()
        val rate = packed ushr 44
        if (rate > 0) into.seconds = (packed and 0xF_FFFF_FFFF) / rate.toDouble()
    }

    private fun comments(body: Cursor, into: Contents) {
        body.skip(body.length()) // 写入工具的名字
        repeat(body.u32().coerceAtMost(10_000).toInt()) {
            val (name, value) = body.take(body.length()).loose().split('=', limit = 2).takeIf { it.size == 2 } ?: return@repeat
            into.add("FLAC 注释", name, value)
        }
    }
}
