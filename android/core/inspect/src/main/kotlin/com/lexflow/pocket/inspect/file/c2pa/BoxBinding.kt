package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.FileFormat
import com.lexflow.pocket.inspect.file.container.Gif
import com.lexflow.pocket.inspect.file.container.Jpeg
import com.lexflow.pocket.inspect.file.container.Png
import com.lexflow.pocket.inspect.file.digest

/** 按文件的段来核对（`c2pa.hash.boxes`）：清单里按顺序列出每一组段的名字和哈希，一段不能多，一段不能少。 */
internal class BoxBinding(private val source: ByteSource, private val format: FileFormat, private val store: Block) {
    fun check(body: Any?, algorithm: String?): Check {
        val blocks =
            when (format) {
                FileFormat.JPEG -> Jpeg.blocks(source)
                FileFormat.PNG -> Png.blocks(source)
                FileFormat.GIF -> Gif.blocks(source)
                else -> return Check.unchecked("${format.label} 文件按段核对的办法还没有定下来")
            }.filter { it.start < store.start || it.start >= store.end }.toMutableList()
        // 凭证占的那几段算作一段，名字固定叫 C2PA。
        blocks.add(blocks.indexOfFirst { it.start >= store.end }.let { if (it < 0) blocks.size else it }, store.copy(name = OWN))

        val groups = body.list("boxes")
        var next = 0
        for ((index, group) in groups.withIndex()) {
            val names = group.list("names")
            // 有的工具不列 PNG 的文件头，它是固定的 8 个字节，藏不了东西。
            if (index == 0 && blocks.first().name == "PNGh" && names.firstOrNull() != "PNGh") next++
            val found = blocks.subList(next, minOf(next + names.size, blocks.size))
            if (names.isEmpty() || found.map { it.name } != names) return Check.mismatch("文件的结构和签名时不一样了")
            next += names.size
            if (names == listOf(OWN)) continue
            val hash = (group.text("alg") ?: algorithm).let { digestOf(it) ?: return Check.unknownHash(it) }
            source.digest(hash, found.first().start, found.last().end)
            if (!hash.digest().contentEquals(group.bytes("hash"))) return Check.mismatch(Binding.CHANGED)
        }
        return if (next == blocks.size && blocks.last().end == source.size) Check.MATCH else Check.mismatch("文件后面多出了没有签名的内容")
    }

    private companion object {
        const val OWN = "C2PA"
    }
}
