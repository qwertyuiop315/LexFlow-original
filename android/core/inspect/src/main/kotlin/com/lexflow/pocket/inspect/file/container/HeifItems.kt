package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.Cursor
import com.lexflow.pocket.inspect.file.cursor
import com.lexflow.pocket.inspect.file.join
import com.lexflow.pocket.inspect.file.loose

/** HEIF 和 AVIF 把 EXIF 和 XMP 当成「条目」存：`iinf` 写着是什么，`iloc` 写着放在哪里。 */
internal class HeifItems(private val source: ByteSource, private val meta: List<Atom>, private val into: Contents) {
    fun read() {
        find("iprp")?.let { sizes(it) }
        val kinds = find("iinf")?.let(::kinds).orEmpty()
        if (kinds.isEmpty()) return
        val places = find("iloc")?.let { places(source.cursor(it.body, it.end - it.body)) }.orEmpty()
        for ((id, kind) in kinds) {
            into.attempt {
                val bytes = places[id].orEmpty().map { (at, size) -> source.cursor(at, size).take() }.join()
                if (kind == "Exif") Cursor(bytes).let { body -> Exif.read(body.skip(body.length()).take(), into) } else Xmp.read(bytes.loose(), into)
            }
        }
    }

    private fun find(type: String): Atom? = meta.firstOrNull { it.type == type }

    private fun sizes(properties: Atom) {
        val container = Bmff.atoms(source, properties.body, properties.end).firstOrNull { it.type == "ipco" } ?: return
        for (atom in Bmff.atoms(source, container.body, container.end)) {
            if (atom.type == "ispe") source.cursor(atom.body + 4, 8).let { into.size(it.u32().toInt(), it.u32().toInt()) }
        }
    }

    /** 只留 EXIF 和 XMP 两种条目：编号对应种类。 */
    private fun kinds(info: Atom): Map<Long, String> {
        val version = source.cursor(info.body, 1).u8()
        return Bmff.atoms(source, info.body + if (version == 0) 6 else 8, info.end).mapNotNull { atom ->
            val body = source.cursor(atom.body, atom.end - atom.body)
            val entry = body.u8()
            if (entry < 2) return@mapNotNull null
            val id = body.skip(3).number(if (entry == 2) 2 else 4)
            val kind = body.skip(2).code()
            val wanted = kind == "Exif" || kind == "mime" && body.run { untilZero(); untilZero().loose() } == "application/rdf+xml"
            if (wanted) id to kind else null
        }.toMap()
    }

    /** 每个条目分成几截，各在文件的什么位置。 */
    private fun places(body: Cursor): Map<Long, List<Pair<Long, Long>>> {
        val version = body.u8()
        val sizes = body.skip(3).u16()
        val (offsetSize, lengthSize, baseSize, indexSize) = List(4) { sizes shr 12 - it * 4 and 0xF }
        val inside = find("idat")?.body ?: 0
        val wide = if (version == 2) 4 else 2
        return List(body.number(wide).toInt()) {
            val id = body.number(wide)
            val method = if (version > 0) body.u16() and 0xF else 0
            if (method > 1) throw BadFile("条目放在别的条目里")
            val base = body.skip(2).number(baseSize) + if (method == 1) inside else 0
            id to List(body.u16()) {
                if (version > 0) body.skip(indexSize)
                base + body.number(offsetSize) to body.number(lengthSize)
            }
        }.toMap()
    }
}
