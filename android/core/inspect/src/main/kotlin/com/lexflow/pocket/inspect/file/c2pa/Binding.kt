package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.FileFormat
import com.lexflow.pocket.inspect.file.digest
import java.security.MessageDigest

/** 从文件里去掉的一段，[start] 到 [end]，不含 [end]。 */
internal data class Gap(val start: Long, val end: Long)

/**
 * 核对文件内容还是不是签名时的样子。
 *
 * 凭证自己也写在文件里，算哈希时要把它去掉。各种格式去掉的办法不同，所以有三种写法：
 * 按字节区间、按文件的段、按 MP4 的盒子。
 */
internal class Binding(private val source: ByteSource, private val format: FileFormat, private val store: Block) {
    /** [updated] 表示凭证后来补充过，它占的地方比 [manifest] 签名时大。 */
    fun check(manifest: Manifest, updated: Boolean): Check {
        val linked = manifest.links.mapNotNull(manifest::find).toSet()
        val found = KINDS.flatMap(manifest::assertions).filter { it in linked }
        val assertion = found.singleOrNull() ?: return Check.unchecked(if (found.isEmpty()) "凭证里没有这个文件内容的哈希" else "凭证里有好几份文件内容的哈希")
        val body = Cbor.decode(assertion.content("cbor") ?: return Check.unchecked("读不懂文件内容的哈希"))
        val algorithm = body.text("alg") ?: manifest.algorithm
        val hash = digestOf(algorithm) ?: return Check.unchecked("用的是不认识的哈希算法 $algorithm")
        return when {
            "data" in assertion.label -> bytes(body, hash, updated)
            "boxes" in assertion.label -> BoxBinding(source, format, store).check(body, algorithm)
            assertion.label.substringBefore("__") == OLDEST_BMFF -> Check.unchecked("用的是已经停用的旧算法")
            else -> BmffBinding(source).check(body, algorithm, hash)
        }
    }

    /** 整个文件去掉几段以后的哈希。去掉的本该只有凭证自己，多出来的要说明，它们改了也看不出来。 */
    private fun bytes(body: Any?, hash: MessageDigest, updated: Boolean): Check {
        val written = body.list("exclusions").map { Gap(it.number("start") ?: -1, (it.number("start") ?: -1) + (it.number("length") ?: -1)) }.sortedBy { it.start }
        val own = written.indexOfFirst { it.start == store.start }
        val growth = if (updated && own >= 0) store.end - written[own].end else 0
        val gaps = written.mapIndexed { i, gap -> if (i < own || own < 0) gap else Gap(if (i == own) gap.start else gap.start + growth, gap.end + growth) }
        if (gaps.any { it.start < 0 || it.end < it.start || it.end > source.size } || gaps.zipWithNext().any { (a, b) -> a.end > b.start }) return Check.mismatch("去掉的区间不对")
        if (own >= 0 && gaps[own].end > store.end) return Check.mismatch("凭证后面夹着没有签名的内容")

        var at = 0L
        for (gap in gaps) {
            source.digest(hash, at, gap.start)
            at = gap.end
        }
        source.digest(hash, at, source.size)
        val loose = gaps.filterIndexed { i, _ -> i != own }.sumOf { it.end - it.start }
        val result = Check.of(body.bytes("hash"), hash.digest(), CHANGED)
        return if (result.state == State.MATCH && loose > 0) result.copy(note = "另有 $loose 个字节不在核对范围里") else result
    }

    companion object {
        const val CHANGED = "文件内容和签名时不一样了"
        private const val OLDEST_BMFF = "c2pa.hash.bmff"
        private val KINDS = listOf("c2pa.hash.data", "c2pa.hash.boxes", OLDEST_BMFF)
    }
}
