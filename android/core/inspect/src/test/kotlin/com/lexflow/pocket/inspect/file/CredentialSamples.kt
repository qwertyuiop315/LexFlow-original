package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.ArraySource
import com.lexflow.pocket.inspect.file.Samples.bytes
import com.lexflow.pocket.inspect.file.Samples.latin
import com.lexflow.pocket.inspect.file.Signing.sha256
import com.lexflow.pocket.inspect.file.c2pa.TrustLists
import java.time.Instant

/** 文件内容的哈希那条断言：标签和内容。 */
internal typealias Binding = Pair<String, Map<String, Any?>>

/** 照 C2PA 2.5 写出带内容凭证的测试文件。每一样都能单独改动，好看清楚改了哪里会被查出来。 */
internal class CredentialSamples(private val algorithm: Signing.Algorithm = Signing.Algorithm.ES256, private val until: Instant = Instant.parse("2027-06-01T00:00:00Z")) {
    private val authority = Signing.Authority()
    private val keys = algorithm.keys()
    private val certificate = authority.issue("测试相机公司", keys, until = until)

    /** 只信任这个测试机构的名单。 */
    val trust = TrustLists(authority.list, authority.list)

    fun read(file: ByteArray, trust: TrustLists = this.trust): FileReading = FileMarks.read(ArraySource(file), true, trust, Samples.NOW)

    /** 一份清单要写的内容。[change] 在签名之后改动断言，用来做坏样本。 */
    class Draft(
        val label: String = "urn:c2pa:test",
        val actions: List<Map<String, Any>> = listOf(action("c2pa.created", "trainedAlgorithmicMedia")),
        val ingredients: List<Map<String, Any>> = emptyList(),
        val kind: String = "c2ma",
        val old: Boolean = false,
        val number: Int? = null,
        val stampedAt: Instant? = null,
        val redacted: List<String> = emptyList(),
        val change: (Map<String, ByteArray>) -> Map<String, ByteArray> = { it },
    )

    fun manifest(draft: Draft, binding: Binding?): ByteArray {
        val assertions =
            buildMap {
                put("c2pa.actions.v2", cbor(mapOf("actions" to draft.actions)))
                draft.ingredients.forEachIndexed { i, body -> put(if (i == 0) "c2pa.ingredient.v3" else "c2pa.ingredient.v3__$i", cbor(body)) }
                binding?.let { (label, body) -> put(label, cbor(body)) }
            }.mapValues { (label, body) -> superbox("cbor", label, box("cbor", body)) }
        val links = assertions.map { (label, box) -> mapOf("url" to "self#jumbf=c2pa.assertions/$label", "hash" to sha256(box.drop(8).toByteArray())) }
        val claim =
            if (draft.old) {
                cbor(mapOf("alg" to "sha256", "claim_generator" to "测试相机/1.0", "signature" to "self#jumbf=c2pa.signature", "assertions" to links))
            } else {
                cbor(mapOf("alg" to "sha256", "claim_generator_info" to mapOf("name" to "测试相机", "version" to "1.0"), "signature" to "self#jumbf=c2pa.signature", "created_assertions" to links) + if (draft.redacted.isEmpty()) emptyMap() else mapOf("redacted_assertions" to draft.redacted))
            }
        return superbox(
            draft.kind,
            draft.label,
            superbox("c2as", "c2pa.assertions", *draft.change(assertions).values.toTypedArray()),
            superbox("c2cl", if (draft.old) "c2pa.claim" else "c2pa.claim.v2", box("cbor", claim)),
            superbox("c2cs", "c2pa.signature", box("cbor", sign(claim, draft))),
        )
    }

    private fun sign(claim: ByteArray, draft: Draft): ByteArray {
        val header = cbor(mapOf(1 to (draft.number ?: algorithm.number), 33 to listOf(certificate, authority.certificate)))
        fun body(purpose: String, content: ByteArray) = cbor(listOf(purpose, header, ByteArray(0), content))
        val signature = algorithm.sign(keys.private, body("Signature1", claim))
        val stamp = draft.stampedAt?.let { mapOf("sigTst2" to mapOf("tstTokens" to listOf(mapOf("val" to authority.stamp(body("CounterSignature", cbor(signature)), it))))) }
        return byteArrayOf(0xD2.toByte()) + cbor(listOf(header, stamp.orEmpty(), null, signature))
    }

    /**
     * 把清单库插进 [base] 的 [at] 处，哈希去掉插进去的这一段。
     *
     * 去掉的长度要写进清单，清单的长度又随这个数变，所以重来几次，直到两边一致。
     */
    fun embed(base: ByteArray, at: Int, wrap: (ByteArray) -> ByteArray, manifests: (Binding) -> List<ByteArray>): ByteArray {
        var length = 0
        while (true) {
            val gap = mapOf("start" to at, "length" to length)
            val binding = "c2pa.hash.data" to mapOf("exclusions" to listOf(gap), "alg" to "sha256", "hash" to sha256(base), "name" to "jumbf manifest", "pad" to ByteArray(0))
            val inserted = wrap(store(manifests(binding)))
            if (inserted.size == length) return base.copyOfRange(0, at) + inserted + base.copyOfRange(at, base.size)
            length = inserted.size
        }
    }

    fun jpeg(manifests: (Binding) -> List<ByteArray>): ByteArray = embed(Samples.jpeg(), 2, ::app11, manifests)

    fun jpeg(draft: Draft = Draft()): ByteArray = jpeg { listOf(manifest(draft, it)) }

    fun png(draft: Draft = Draft()): ByteArray = embed(Samples.png(), 33, { Samples.chunk("caBX", it) }) { listOf(manifest(draft, it)) }

    fun mp3(draft: Draft = Draft()): ByteArray {
        val about = byteArrayOf(0) + "application/c2pa".latin() + byteArrayOf(0, 0, 0)
        var file = ByteArray(0)
        // 清单放在 ID3 标签里，标签开头写着总长度，长度也在哈希里，所以先占好位置再算。
        repeat(4) {
            val at = file.size.coerceAtLeast(1).let { 10 + 10 + about.size }
            val length = (file.size - AUDIO.size - at).coerceAtLeast(0)
            val hash = sha256(file.take(at).toByteArray() + file.drop(at + length))
            val binding = "c2pa.hash.data" to mapOf("exclusions" to listOf(mapOf("start" to at, "length" to length)), "alg" to "sha256", "hash" to hash, "pad" to ByteArray(0))
            file = Samples.id3(Samples.frame("GEOB", about + store(listOf(manifest(draft, binding))))) + AUDIO
        }
        return file
    }

    fun mp4(draft: Draft = Draft(), binding: (ByteArray) -> Map<String, Any?>): ByteArray {
        val base = Samples.mp4()
        fun build(hashed: ByteArray): ByteArray {
            val store = store(listOf(manifest(draft, "c2pa.hash.bmff.v3" to binding(hashed))))
            return base.copyOfRange(0, MP4_HEAD) + Samples.box("uuid", UUID, ByteArray(4), "manifest\u0000".latin(), ByteArray(8), store) + base.copyOfRange(MP4_HEAD, base.size)
        }
        // 盒子的位置也参与哈希，所以先占好位置，再用占好位置的文件算。
        return build(build(base))
    }

    companion object {
        private val AUDIO = byteArrayOf(-1, -5, 0x90.toByte(), 0) + ByteArray(400)
        private const val MP4_HEAD = 20
        val UUID = "d8fec3d61b0e483c92975828877ec481".chunked(2).map { it.toInt(16).toByte() }.toByteArray()

        fun action(name: String, source: String? = null, software: String? = null): Map<String, Any> =
            buildMap {
                put("action", name)
                source?.let { put("digitalSourceType", "http://cv.iptc.org/newscodes/digitalsourcetype/$it") }
                software?.let { put("softwareAgent", mapOf("name" to it)) }
            }

        /** 说明用到了 [manifest] 这份清单，并记下它当时的哈希。 */
        fun ingredient(label: String, manifest: ByteArray?, parent: Boolean = true): Map<String, Any> =
            mapOf(
                "relationship" to if (parent) "parentOf" else "componentOf",
                "activeManifest" to mapOf("url" to "self#jumbf=/c2pa/$label", "hash" to (manifest?.let { sha256(it.drop(8).toByteArray()) } ?: ByteArray(32))),
            )

        fun box(type: String, vararg parts: ByteArray) = Samples.box(type, *parts)

        fun superbox(kind: String, label: String, vararg parts: ByteArray): ByteArray =
            box("jumb", box("jumd", kind.latin(), byteArrayOf(0, 0x11, 0, 0x10, 0x80.toByte(), 0, 0, 0xAA.toByte(), 0, 0x38, 0x9B.toByte(), 0x71, 3), label.toByteArray(), byteArrayOf(0)), *parts)

        fun store(manifests: List<ByteArray>): ByteArray = superbox("c2pa", "c2pa", *manifests.toTypedArray())

        /** 一段最多 64 KB，放不下就拆开，每一段都重复一遍盒头。 */
        fun app11(store: ByteArray): ByteArray =
            store.drop(8).chunked(60_000).mapIndexed { i, part -> Samples.segment(0xEB, "JP".latin() + byteArrayOf(0, 1) + bytes { writeInt(i + 1) } + store.copyOf(8) + part.toByteArray()) }.reduce(ByteArray::plus)

        fun cbor(value: Any?): ByteArray =
            when (value) {
                null -> byteArrayOf(0xF6.toByte())
                is Boolean -> byteArrayOf(if (value) 0xF5.toByte() else 0xF4.toByte())
                is Int -> if (value >= 0) head(0, value) else head(1, -1 - value)
                is String -> value.toByteArray().let { head(3, it.size) + it }
                is ByteArray -> head(2, value.size) + value
                is List<*> -> value.fold(head(4, value.size)) { all, item -> all + cbor(item) }
                is Map<*, *> -> value.entries.fold(head(5, value.size)) { all, (key, item) -> all + cbor(key) + cbor(item) }
                else -> error("测试里没有用到 $value")
            }

        private fun head(kind: Int, size: Int): ByteArray =
            when {
                size < 24 -> bytes { writeByte(kind shl 5 or size) }
                size < 0x100 -> bytes { writeByte(kind shl 5 or 24); writeByte(size) }
                size < 0x10000 -> bytes { writeByte(kind shl 5 or 25); writeShort(size) }
                else -> bytes { writeByte(kind shl 5 or 26); writeInt(size) }
            }
    }
}
