package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.loose

/** 早期的 IPTC 记录，放在 Photoshop 的资源块里，资源编号 0x0404。 */
internal object Iptc {
    private const val RECORDS = 0x0404

    /** 第 2 组里和来源有关的几项，名字按 IPTC IIM 4.2。 */
    private val NAMES = mapOf(65 to "OriginatingProgram", 80 to "By-line", 110 to "Credit", 115 to "Source", 116 to "CopyrightNotice", 120 to "Caption")

    fun read(body: Cursor, into: Contents) {
        while (body.left >= 12 && body.code() == "8BIM") {
            val id = body.u16()
            val name = body.u8()
            body.skip(name + 1 - name % 2) // 名字连同长度字节要凑成偶数
            val resource = body.take(body.length())
            if (id == RECORDS) into.attempt { records(Cursor(resource), into) }
            if (resource.size % 2 == 1 && body.left > 0) body.skip(1)
        }
    }

    private fun records(body: Cursor, into: Contents) {
        while (body.left >= 5 && body.u8() == 0x1C) {
            val group = body.u8()
            val name = NAMES[body.u8()]
            val value = body.take(body.u16())
            if (group == 2 && name != null) into.add("IPTC", name, value.loose())
        }
    }
}
