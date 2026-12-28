package com.lexflow.pocket.inspect.file.container

import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Contents

/**
 * XMP 是一小段 XML，这里只取出字段名和值。
 *
 * 自己扫一遍，不用系统的 XML 解析器：它会去展开实体、读外部文件，碰到一处不规范就整份不认，
 * 而各家工具写的 XMP 并不都规范。
 */
internal class Xmp private constructor(private val xml: String, private val into: Contents) {
    private class Element(val name: String, var parent: Boolean = false, val text: StringBuilder = StringBuilder())

    private val open = ArrayDeque<Element>()

    /** 前缀可以随便起，命名空间地址才算数。同一份 XMP 里前缀不会换意思，所以只记一张表。 */
    private val spaces = mutableMapOf<String, String>()

    private fun scan() {
        var at = 0
        while (true) {
            val tag = xml.indexOf('<', at)
            if (tag < 0) return
            open.lastOrNull()?.text?.append(unescape(xml.substring(at, tag)))
            at =
                when {
                    xml.startsWith("<!--", tag) -> after("-->", tag)
                    xml.startsWith("<![CDATA[", tag) -> after("]]>", tag).also { open.lastOrNull()?.text?.append(xml, tag + 9, it - 3) }
                    xml.startsWith("<?", tag) || xml.startsWith("<!", tag) -> after(">", tag)
                    xml.startsWith("</", tag) -> after(">", tag).also { close() }
                    else -> start(tag + 1)
                }
        }
    }

    private fun after(mark: String, from: Int): Int = xml.indexOf(mark, from).let { if (it < 0) throw BadFile("XMP 不完整") else it + mark.length }

    /** 读开始标签：先认下命名空间，再把属性当字段记下来。 */
    private fun start(from: Int): Int {
        var at = wordEnd(from)
        val name = xml.substring(from, at)
        val attributes = mutableListOf<Pair<String, String>>()
        while (true) {
            while (at < xml.length && xml[at].isWhitespace()) at++
            if (at >= xml.length) throw BadFile("XMP 不完整")
            if (xml[at] == '>' || xml[at] == '/') break
            val key = xml.substring(at, wordEnd(at))
            val quote = (at + key.length until xml.length).firstOrNull { xml[it] == '"' || xml[it] == '\'' || xml[it] == '>' }
            if (key.isEmpty() || quote == null || xml[quote] == '>') throw BadFile("XMP 的属性不完整")
            at = after(xml[quote].toString(), quote + 1)
            val value = unescape(xml.substring(quote + 1, at - 1))
            if (key.startsWith("xmlns:")) spaces[key.substring(6)] = value else attributes += key to value
        }
        open.lastOrNull()?.parent = true
        if (open.size > DEEPEST) throw BadFile("XMP 套得太深")
        open += Element(known(name))
        for ((key, value) in attributes) {
            val field = known(key)
            if (field == "rdf:resource") add(property(), value) else if (!field.isFrame()) add(field, value)
        }
        return if (xml[at] == '/') after(">", at).also { close() } else at + 1
    }

    private fun wordEnd(from: Int): Int = (from until xml.length).firstOrNull { xml[it].isWhitespace() || xml[it] in "=/>" } ?: xml.length

    private fun close() {
        val name = property()
        val element = open.removeLastOrNull() ?: return
        if (!element.parent) add(name, element.text.toString())
    }

    /** 列表的内容写在 `rdf:li` 里，字段名要往外找到第一个不属于 RDF 框架的元素。 */
    private fun property(): String? = open.lastOrNull { !it.name.isFrame() }?.name

    private fun add(name: String?, value: String) {
        if (name != null) into.add(PLACE, name, value)
    }

    private fun known(name: String): String {
        val prefix = name.substringBefore(':', "")
        return SPACES[spaces[prefix]]?.let { it + name.substring(prefix.length) } ?: name
    }

    private fun String.isFrame(): Boolean = substringBefore(':', "") in FRAME

    companion object {
        const val PLACE = "XMP"
        private const val DEEPEST = 64
        private val FRAME = setOf("rdf", "x", "xml", "")

        /** 要用到的命名空间，统一换成各自规范里的常用前缀。 */
        private val SPACES =
            mapOf(
                "http://www.w3.org/1999/02/22-rdf-syntax-ns#" to "rdf",
                "adobe:ns:meta/" to "x",
                "http://ns.adobe.com/xap/1.0/" to "xmp",
                "http://ns.adobe.com/xap/1.0/sType/ResourceEvent#" to "stEvt",
                "http://ns.adobe.com/photoshop/1.0/" to "photoshop",
                "http://purl.org/dc/elements/1.1/" to "dc",
                "http://ns.adobe.com/tiff/1.0/" to "tiff",
                "http://ns.adobe.com/exif/1.0/" to "exif",
                "http://iptc.org/std/Iptc4xmpExt/2008-02-29/" to "Iptc4xmpExt",
                "http://www.tc260.org.cn/ns/AIGC/1.0/" to "TC260",
            )

        fun read(text: String, into: Contents) = Xmp(text, into).scan()

        private val ENTITIES = mapOf("lt" to '<', "gt" to '>', "amp" to '&', "quot" to '"', "apos" to '\'')

        /** 只认 XML 自带的五个实体和字符编号，别的照原样留着。 */
        fun unescape(text: String): String {
            if ('&' !in text) return text
            return buildString(text.length) {
                var at = 0
                while (at < text.length) {
                    // 只在后面几个字里找分号：全是「&」的一大段，每个都一路找到头就卡死了。
                    val end = if (text[at] == '&') (at + 1..minOf(at + 10, text.length - 1)).firstOrNull { text[it] == ';' } else null
                    val char = end?.let { entity(text.substring(at + 1, it)) }
                    append(char ?: text[at])
                    at = if (char == null) at + 1 else end + 1
                }
            }
        }

        private fun entity(name: String): Any? =
            ENTITIES[name]
                ?: name.takeIf { it.startsWith("#") }
                    ?.let { if (it.startsWith("#x")) it.drop(2).toIntOrNull(16) else it.drop(1).toIntOrNull() }
                    ?.takeIf(Character::isValidCodePoint)
                    ?.let { String(Character.toChars(it)) }
    }
}
