package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.container.Atom
import com.lexflow.pocket.inspect.file.container.Bmff
import com.lexflow.pocket.inspect.file.digest
import java.nio.ByteBuffer
import java.security.MessageDigest

/** MP4、HEIF 这类文件按盒子核对（`c2pa.hash.bmff` 第二、三版）：列出哪些盒子不算，其余的连同所在位置一起算。 */
internal class BmffBinding(private val source: ByteSource) {
    fun check(body: Any?, algorithm: String?, hash: MessageDigest): Check {
        val roots = Bmff.atoms(source, 0, source.size).toList()
        val rules = body.list("exclusions").map { Rule(source, it) }
        val whole = body.bytes("hash")
        val trees = body.list("merkle")
        when {
            roots.any { it.type == "moof" } -> return Check.unchecked("分成很多小段的视频，这里还不会核对")
            rules.size > MOST_RULES || rules.any { !it.readable } -> return Check.unchecked("读不懂哪些盒子不参与核对")
            whole == null && trees.isEmpty() -> return Check.unchecked("凭证里没有这个文件内容的哈希")
        }
        if (whole != null) {
            for (root in roots) add(root, rules.flatMap { it.gaps(root) }.sortedBy { it.start }, hash)
            if (!hash.digest().contentEquals(whole)) return Check.mismatch(Binding.CHANGED)
        }
        return if (trees.isEmpty()) Check.MATCH else MerkleBinding(source).check(roots.filter { it.type == "mdat" }, trees, algorithm)
    }

    /** 最外层的盒子只要没有整个去掉，就先算它的位置，再算内容。这样盒子换了顺序也看得出来。 */
    private fun add(root: Atom, gaps: List<Gap>, hash: MessageDigest) {
        if (gaps.any { it.start == root.start && it.end == root.end }) return
        hash.update(ByteBuffer.allocate(8).putLong(root.start).array())
        var at = root.start
        for (gap in gaps) {
            source.digest(hash, at, gap.start)
            at = maxOf(at, gap.end)
        }
        source.digest(hash, at, root.end)
    }

    /** 一条「不算哪些盒子」的规则：路径、长度、版本、标志和内容都符合才算。 */
    private class Rule(private val source: ByteSource, private val rule: Any?) {
        private val path = rule.text("xpath").orEmpty().split('/').filter { it.isNotEmpty() }

        /** 路径里还能写「第几个」，真实文件里没见过，见到了就说读不懂。 */
        val readable = path.isNotEmpty() && path.none { '[' in it }

        fun gaps(root: Atom): List<Gap> {
            if (root.type != path.first()) return emptyList()
            return path.drop(1).fold(listOf(root)) { parents, name -> parents.flatMap(::children).filter { it.type == name } }.filter(::matches).flatMap(::cut)
        }

        /** `meta` 开头有四个字节的版本号，里面的盒子从那后面开始。 */
        private fun children(atom: Atom): List<Atom> = Bmff.atoms(source, atom.body + if (atom.type == "meta") 4 else 0, atom.end).toList()

        private fun matches(atom: Atom): Boolean {
            val size = atom.end - atom.start
            val version = rule.number("version")
            val flags = rule.bytes("flags")
            return (rule.number("length") ?: size) == size &&
                (version == null || source.read(atom.body, 1)[0].toLong() == version) &&
                (flags == null || sameFlags(source.read(atom.body + 1, 3), flags)) &&
                rule.list("data").all { sameData(atom, it) }
        }

        private fun sameFlags(actual: ByteArray, wanted: ByteArray): Boolean =
            if (rule["exact"] != false) actual.contentEquals(wanted) else wanted.size == 3 && actual.indices.all { actual[it].toInt() and wanted[it].toInt() == wanted[it].toInt() }

        private fun sameData(atom: Atom, data: Any?): Boolean {
            val offset = data.number("offset") ?: return false
            val value = data.bytes("value") ?: return false
            return offset in 0..atom.end - atom.start - value.size && source.read(atom.start + offset, value.size).contentEquals(value)
        }

        /** 默认去掉整个盒子。写了 `subset` 就只去掉其中几截，长度为 0 表示一直到盒子末尾。 */
        private fun cut(atom: Atom): List<Gap> {
            val size = atom.end - atom.start
            val subsets = rule.list("subset").ifEmpty { return listOf(Gap(atom.start, atom.end)) }
            return subsets.mapNotNull { subset ->
                val offset = subset.number("offset")?.takeIf { it in 0..size } ?: return@mapNotNull null
                val length = subset.number("length")?.takeIf { it in 1..size - offset } ?: (size - offset)
                Gap(atom.start + offset, atom.start + offset + length)
            }
        }
    }

    private companion object {
        /** 正常工具只写十条以内。 */
        const val MOST_RULES = 100
    }
}
