package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.container.Atom
import com.lexflow.pocket.inspect.file.digest

/** 视频数据可以切成小块各算各的哈希，再两两合并成一棵树，凭证里只存其中一层。这里从小块重新算到那一层。 */
internal class MerkleBinding(private val source: ByteSource) {
    fun check(payloads: List<Atom>, trees: List<Any?>, algorithm: String?): Check {
        if (payloads.size != trees.size) return Check.mismatch("文件的结构和签名时不一样了")
        for ((payload, tree) in payloads.zip(trees)) {
            val hash = (tree.text("alg") ?: algorithm).let { digestOf(it) ?: return Check.unknownHash(it) }
            val row = tree.list("hashes")
            val cuts = cuts(payload, tree) ?: return Check.unchecked("视频数据切块的写法读不懂")
            var level = cuts.zipWithNext { from, to -> hash.also { source.digest(it, from, to) }.digest() }
            // 单出来的一个不用配对，原样升到上一层。
            while (level.size > maxOf(row.size, 1)) level = level.chunked(2) { pair -> if (pair.size == 1) pair[0] else hash.digest(pair[0] + pair[1]) }
            if (level.size != row.size || level.indices.any { !level[it].contentEquals(row[it] as? ByteArray) }) return Check.mismatch(Binding.CHANGED)
        }
        return Check.MATCH
    }

    /** 每一小块的边界。盒子开头固定跳过 16 个字节，好让长短两种盒头用同一条规则。 */
    private fun cuts(payload: Atom, tree: Any?): List<Long>? {
        val start = minOf(payload.start + 16, payload.end)
        val fixed = tree.number("fixedBlockSize")
        val sizes = tree.list("variableBlockSizes").map { it as? Long ?: -1 }
        return when {
            sizes.isNotEmpty() -> sizes.runningFold(start, Long::plus).takeIf { sizes.all { size -> size >= 0 } && it.last() == payload.end }
            fixed == null -> listOf(start, payload.end)
            fixed <= 0 || (payload.end - start) / fixed > MOST_CUTS -> null
            else -> (start until payload.end step fixed) + payload.end
        }
    }

    private companion object {
        const val MOST_CUTS = 200_000
    }
}
