package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.cursor
import com.lexflow.pocket.inspect.file.loose

/** 一个盒子。[start] 是盒头的位置，[body] 是内容的位置。 */
internal data class Atom(val type: String, val start: Long, val body: Long, val end: Long)

/** MP4、MOV、M4A、HEIF 和 AVIF 都是盒子套盒子。视频数据本身不读，只看装说明文字的盒子。 */
internal class Bmff(private val source: ByteSource, private val into: Contents) {
    fun read() =
        into.attempt {
            for (atom in atoms(source, 0, source.size)) into.attempt { top(atom) }
        }

    private fun top(atom: Atom) {
        when (atom.type) {
            "moov" -> movie(atom)
            "meta" -> meta(atom)
            "uuid" -> uuid(atom)
        }
    }

    private fun movie(moov: Atom) =
        inside(moov) { atom ->
            when (atom.type) {
                "mvhd" -> {
                    val body = body(atom)
                    val wide = body.u8() == 1
                    val scale = body.skip(if (wide) 19 else 11).u32()
                    if (scale > 0) into.seconds = body.number(if (wide) 8 else 4) / scale.toDouble()
                }
                "trak" -> inside(atom) { if (it.type == "tkhd") trackSize(it) }
                "udta" -> inside(atom, ::userData)
                "meta" -> meta(atom)
            }
        }

    /** 宽高在盒子最后 8 个字节，是 16.16 的定点数。 */
    private fun trackSize(atom: Atom) = source.cursor(atom.end - 8, 8).let { into.size(it.u16(), it.skip(2).u16()) }

    private fun userData(atom: Atom) {
        when {
            atom.type == "meta" -> meta(atom)
            atom.type == "XMP_" -> Xmp.read(body(atom).take().loose(), into)
            // QuickTime 的老写法：两个字节长度、两个字节语言，后面是文字。
            atom.type.startsWith("©") -> body(atom).let { into.add("QuickTime 说明", atom.type, it.take(it.u16().also { _ -> it.skip(2) }).loose()) }
        }
    }

    /** `keys` 列出名字，`ilst` 按编号给出内容；没有 `keys` 时，内容盒的类型就是名字。 */
    private fun meta(atom: Atom) {
        val children = atoms(source, atom.body + metaHeader(atom), atom.end).toList()
        var names = emptyList<String>()
        for (child in children) {
            into.attempt {
                when (child.type) {
                    "keys" -> names = keys(body(child))
                    "ilst" -> inside(child) { item(it, names) }
                }
            }
        }
        into.attempt { HeifItems(source, children, into).read() }
    }

    /** 苹果的 `meta` 没有四个字节的版本号，直接从 `hdlr` 开始。 */
    private fun metaHeader(atom: Atom): Int = if (source.cursor(atom.body + 4, 4).code() == "hdlr") 0 else 4

    private fun keys(body: Cursor): List<String> {
        val count = body.skip(4).u32()
        return List(count.coerceAtMost(1_000).toInt()) {
            val size = body.u32().toInt()
            body.skip(4).take(size - 8).loose()
        }
    }

    private fun item(atom: Atom, names: List<String>) {
        val index = Cursor(atom.type.toByteArray(Charsets.ISO_8859_1)).u32()
        val parts = atoms(source, atom.body, atom.end).toList()
        val own = parts.firstOrNull { it.type == "name" }?.let { body(it).skip(4).take().loose() }
        val name = own ?: names.getOrNull(index.toInt() - 1) ?: atom.type
        for (data in parts.filter { it.type == "data" }) {
            val body = body(data)
            val kind = body.u32()
            // 0 是没写明类型，1 是 UTF-8 文字，其余是封面图和数字。
            if (kind <= 1) into.add("MP4 元数据", name, body.skip(4).take().loose())
        }
    }

    private fun uuid(atom: Atom) {
        val id = source.cursor(atom.body, 16).take().toHexString()
        val body = source.cursor(atom.body + 16, atom.end - atom.body - 16)
        when (id) {
            XMP -> Xmp.read(body.take().loose(), into)
            C2PA -> {
                val purpose = body.skip(4).untilZero().loose()
                if (purpose != "merkle") into.addStore(body.skip(8).take(), listOf(Block("C2PA", atom.start, atom.end - atom.start)))
            }
        }
    }

    private fun body(atom: Atom): Cursor = source.cursor(atom.body, atom.end - atom.body)

    private inline fun inside(atom: Atom, read: (Atom) -> Unit) {
        for (child in atoms(source, atom.body, atom.end)) into.attempt { read(child) }
    }

    companion object {
        const val C2PA = "d8fec3d61b0e483c92975828877ec481"
        private const val XMP = "be7acfcb97a942e89c71999491e3afac"

        /** [from] 到 [to] 之间并排放着的盒子。 */
        fun atoms(source: ByteSource, from: Long, to: Long): Sequence<Atom> =
            sequence {
                var at = from
                while (at + 8 <= to) {
                    val head = source.cursor(at, 8)
                    val short = head.u32()
                    val type = head.code()
                    // 1 表示真正的长度是后面 8 个字节，0 表示一直到结尾。
                    val header = if (short == 1L) 16 else 8
                    val size =
                        when (short) {
                            0L -> to - at
                            1L -> source.cursor(at + 8, 8).u64()
                            else -> short
                        }
                    if (size < header || size > to - at) throw BadFile("盒子的长度不对")
                    yield(Atom(type, at, at + header, at + size))
                    at += size
                }
            }
    }
}
