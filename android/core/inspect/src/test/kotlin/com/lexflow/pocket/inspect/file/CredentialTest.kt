package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.file.CredentialSamples.Companion.action
import com.lexflow.pocket.inspect.file.CredentialSamples.Companion.ingredient
import com.lexflow.pocket.inspect.file.CredentialSamples.Draft
import com.lexflow.pocket.inspect.file.Signing.Algorithm
import com.lexflow.pocket.inspect.file.Signing.sha256
import com.lexflow.pocket.inspect.file.c2pa.TrustLists
import com.lexflow.pocket.model.Verdict
import java.nio.ByteBuffer
import java.security.NoSuchAlgorithmException
import java.time.Instant
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CredentialTest {
    private val samples = CredentialSamples()

    private fun FileReading.details(id: String = "credential") = card(id).details.joinToString("\n")

    @Test
    fun `凭证有效并写明AI生成时，三项都对得上，结论是写明`() {
        for (file in listOf(samples.jpeg(), samples.png(), samples.mp3())) {
            val reading = samples.read(file)
            assertEquals(Verdict.DECLARED, reading.verdict)
            assertTrue(reading.details().contains("签名：对得上\n凭证里的说明：对得上\n文件内容：对得上"))
            assertTrue(reading.card("credential").observation.contains("由训练出来的生成式 AI 生成"))
        }
    }

    @Test
    fun `认得规范允许的签名算法，第一版声明也读得了`() {
        // Ed25519 要安卓 13 才有。旧手机造不出这种样本，这一种就跳过；电脑上一种都不许少。
        val onPhone = System.getProperty("java.vm.name") == "Dalvik"
        for (algorithm in Algorithm.entries) {
            val samples =
                try {
                    CredentialSamples(algorithm)
                } catch (missing: NoSuchAlgorithmException) {
                    if (onPhone && algorithm == Algorithm.EdDSA) continue
                    throw missing
                }
            assertEquals(algorithm.name, Verdict.DECLARED, samples.read(samples.jpeg(Draft(old = true))).verdict)
        }
    }

    @Test
    fun `签名的算法不认识时，说没有核对，不说对也不说错`() {
        val reading = samples.read(samples.jpeg(Draft(number = -99)))
        assertEquals(Verdict.CLUES, reading.verdict)
        assertTrue(reading.details().contains("签名：没有核对（用的是不认识的签名算法（编号 -99））"))
    }

    @Test
    fun `文件内容改过一个字节就对不上，单独成卡，只当线索`() {
        val file = samples.jpeg()
        file[file.size - 6]++
        val reading = samples.read(file)
        assertEquals(Verdict.CLUES, reading.verdict)
        assertTrue(reading.card("credential-broken").observation.contains("文件内容和签名时不一样了"))
        assertTrue(reading.cards.none { it.id == "credential" })
    }

    @Test
    fun `签名被改过，凭证说的话就不采信`() {
        val file = samples.jpeg()
        file[lastSignatureByte(file)]++
        val reading = samples.read(file)
        assertNull(reading.verdict)
        assertTrue(reading.card("credential-broken").observation.contains("签名和内容对不上"))
    }

    @Test
    fun `断言被改、被删、被多塞一条，都会查出来`() {
        fun swap(change: (Map<String, ByteArray>) -> Map<String, ByteArray>) = samples.read(samples.jpeg(Draft(change = change)))
        val edited = swap { all -> all.mapValues { (label, body) -> if ("actions" in label) String(body, Charsets.ISO_8859_1).replace("trained", "Trained").toByteArray(Charsets.ISO_8859_1) else body } }
        assertTrue(edited.card("credential-broken").observation.contains("这条说明被改过：c2pa.actions.v2"))
        assertTrue(swap { it - "c2pa.actions.v2" }.card("credential-broken").observation.contains("少了一条说明：c2pa.actions.v2"))
        val extra = CredentialSamples.superbox("cbor", "com.example.extra", CredentialSamples.box("cbor", CredentialSamples.cbor("多出来的")))
        assertTrue(swap { it + ("com.example.extra" to extra) }.card("credential-broken").observation.contains("多出一条没有签名的说明：com.example.extra"))
        for (reading in listOf(edited)) assertNull(reading.verdict)
    }

    @Test
    fun `签发机构在名单里的拍摄凭证才算拍摄凭证`() {
        val file = samples.jpeg(Draft(actions = listOf(action("c2pa.created", "digitalCapture"))))
        val trusted = samples.read(file)
        assertEquals(Verdict.CAPTURED, trusted.verdict)
        assertTrue(trusted.card("credential").limit.contains("对着屏幕或照片翻拍"))
        // 换成官方名单，测试机构就不在里面了：自己签的证书谁都能做。
        val unknown = samples.read(file, TrustLists.OFFICIAL)
        assertNull(unknown.verdict)
        assertTrue(unknown.card("credential").limit.contains("不在 C2PA 官方信任名单里"))
    }

    @Test
    fun `拍摄以后又编辑过，或者证书过期又没有时间戳，都不算拍摄凭证`() {
        val edited = samples.jpeg(Draft(actions = listOf(action("c2pa.created", "digitalCapture"), action("c2pa.edited"))))
        assertNull(samples.read(edited).verdict)

        val expired = CredentialSamples(until = Instant.parse("2026-06-01T00:00:00Z"))
        val capture = listOf(action("c2pa.created", "digitalCapture"))
        assertNull(expired.read(expired.jpeg(Draft(actions = capture))).verdict)
        val stamped = expired.read(expired.jpeg(Draft(actions = capture, stampedAt = Instant.parse("2026-05-01T04:00:00Z"))))
        assertEquals(Verdict.CAPTURED, stamped.verdict)
        assertTrue(stamped.details().contains("签名时间：2026-05-01，有时间戳证明"))
    }

    @Test
    fun `盖时间戳的机构不在名单里，时间照写，但不能拿来当证明`() {
        val expired = CredentialSamples(until = Instant.parse("2026-06-01T00:00:00Z"))
        val file = expired.jpeg(Draft(actions = listOf(action("c2pa.created", "digitalCapture")), stampedAt = Instant.parse("2026-05-01T04:00:00Z")))
        val reading = expired.read(file, TrustLists(expired.trust.signers, TrustLists.OFFICIAL.timeStampers))
        assertNull(reading.verdict)
        assertTrue(reading.details().contains("签名时间：2026-05-01，但是盖时间戳的机构不在官方名单里"))
        assertTrue(reading.card("credential").limit.contains("证书已经过期，又没有可信的时间戳"))
    }

    @Test
    fun `凭证只写了生成工具的名字，没写来源类型，算线索`() {
        val reading = samples.read(samples.jpeg(Draft(actions = listOf(action("c2pa.created", software = "Dreamina/7.5.0")))))
        assertEquals(Verdict.CLUES, reading.verdict)
        assertEquals(listOf("内容凭证 softwareAgent：Dreamina/7.5.0"), reading.card("generator-trace").details)
    }

    @Test
    fun `原图是AI做的，编辑以后重新签名，也看得出来`() {
        val file =
            samples.jpeg { binding ->
                val parent = samples.manifest(Draft("urn:c2pa:parent"), binding)
                listOf(parent, samples.manifest(Draft(actions = listOf(action("c2pa.opened"), action("c2pa.edited", software = "修图软件")), ingredients = listOf(ingredient("urn:c2pa:parent", parent))), binding))
            }
        val reading = samples.read(file)
        assertEquals(Verdict.DECLARED, reading.verdict)
        assertTrue(reading.card("credential").observation.contains("它的上一个版本或用到的素材写明是由训练出来的生成式 AI 生成"))
        assertTrue(reading.details().contains("操作：c2pa.edited，修图软件"))
    }

    @Test
    fun `素材的凭证和记下的哈希对不上，就不采信它写的来源`() {
        val file =
            samples.jpeg { binding ->
                val parent = samples.manifest(Draft("urn:c2pa:parent"), binding)
                listOf(parent, samples.manifest(Draft(actions = listOf(action("c2pa.opened")), ingredients = listOf(ingredient("urn:c2pa:parent", null))), binding))
            }
        val reading = samples.read(file)
        assertNull(reading.verdict)
        assertTrue(reading.details().contains("核对不上，不采信"))
    }

    /** 签名和声明原样不动，把 [labels] 这几条说明换成 [forged] 里同名的。 */
    private fun swapped(forged: Draft, binding: Binding, vararg labels: String): (Map<String, ByteArray>) -> Map<String, ByteArray> {
        var fakes = emptyMap<String, ByteArray>()
        samples.manifest(Draft(forged.label, forged.actions, forged.ingredients, change = { all -> all.also { fakes = it } }), binding)
        return { all -> all.mapValues { (label, body) -> if (labels.any { label.startsWith(it) }) fakes.getValue(label) else body } }
    }

    private fun redacting(target: String, vararg labels: String) = labels.map { "self#jumbf=/c2pa/$target/c2pa.assertions/$it" }

    @Test
    fun `塞一份假清单，说真凭证的说明都删掉了，不能借此换上自己写的`() {
        val lie = redacting("urn:c2pa:test", "c2pa.actions.v2", "c2pa.ingredient.v3", "c2pa.hash.data")
        val file =
            samples.jpeg { binding ->
                val fake = samples.manifest(Draft("urn:c2pa:fake", redacted = lie), binding)
                val ingredients = listOf(ingredient("urn:c2pa:fake", fake))
                val forged = Draft(actions = listOf(action("c2pa.created", "digitalCapture")), ingredients = ingredients)
                val elsewhere = "c2pa.hash.data" to mapOf("alg" to "sha256", "hash" to ByteArray(32))
                listOf(fake, samples.manifest(Draft(actions = listOf(action("c2pa.edited")), ingredients = ingredients, change = swapped(forged, binding, "c2pa.actions", "c2pa.hash")), elsewhere))
            }
        val reading = samples.read(file)
        assertNull(reading.verdict)
        assertTrue(reading.card("credential-broken").observation.contains("这条说明被改过"))
    }

    @Test
    fun `后来的版本按规定删掉旧版本的说明，不算缺；自己说删掉自己的、说删了却还留着的，都不行`() {
        fun chain(removed: List<String>, change: (Map<String, ByteArray>) -> Map<String, ByteArray>) =
            samples.read(
                samples.jpeg { binding ->
                    val note = listOf(ingredient("urn:c2pa:none", null, parent = false))
                    val first = samples.manifest(Draft("urn:c2pa:first", ingredients = note, change = change), binding)
                    listOf(first, samples.manifest(Draft(actions = listOf(action("c2pa.opened")), ingredients = listOf(ingredient("urn:c2pa:first", first)), redacted = removed), binding))
                },
            )
        val dropped = redacting("urn:c2pa:first", "c2pa.ingredient.v3")
        val allowed = chain(dropped) { it - "c2pa.ingredient.v3" }
        assertEquals(Verdict.DECLARED, allowed.verdict)
        assertTrue(chain(emptyList()) { it - "c2pa.ingredient.v3" }.details().contains("核对不上，不采信"))
        assertTrue(chain(dropped) { it }.details().contains("核对不上，不采信"))
        assertTrue(chain(redacting("urn:c2pa:first", "c2pa.actions.v2")) { it - "c2pa.actions.v2" }.details().contains("核对不上，不采信"))

        val own = samples.read(samples.jpeg(Draft(redacted = redacting("urn:c2pa:test", "c2pa.ingredient.v3"), ingredients = listOf(ingredient("urn:c2pa:none", null)), change = { it - "c2pa.ingredient.v3" })))
        assertTrue(own.card("credential-broken").observation.contains("少了一条说明：c2pa.ingredient.v3"))
    }

    @Test
    fun `信不过的素材，它再往下指着的也不信`() {
        val file =
            samples.jpeg { binding ->
                val deep = samples.manifest(Draft("urn:c2pa:deep"), binding)
                val fake = samples.manifest(Draft("urn:c2pa:fake", actions = listOf(action("c2pa.opened")), ingredients = listOf(ingredient("urn:c2pa:deep", deep))), binding)
                listOf(deep, fake, samples.manifest(Draft(actions = listOf(action("c2pa.opened")), ingredients = listOf(ingredient("urn:c2pa:fake", null))), binding))
            }
        val reading = samples.read(file)
        assertNull("真图的凭证里换掉一份素材，不能把它说成 AI 图", reading.verdict)
        assertEquals(2, reading.card("credential").details.count { "核对不上，不采信" in it })
    }

    @Test
    fun `清单互相指着，也只各看一次`() {
        val file =
            samples.jpeg { binding ->
                listOf("a" to "b", "b" to "a").map { (own, other) -> samples.manifest(Draft("urn:$own", ingredients = listOf(ingredient("urn:$other", null), ingredient("urn:$own", null))), binding) }
            }
        assertEquals(1, samples.read(file).card("credential").details.count { it.startsWith("之前的版本或素材 1：") })
    }

    @Test
    fun `只补充说明的更新清单，沿着上一个版本去找文件内容的哈希`() {
        val file =
            samples.jpeg { binding ->
                val first = samples.manifest(Draft("urn:c2pa:first"), binding)
                listOf(first, samples.manifest(Draft(kind = "c2um", actions = listOf(action("c2pa.published")), ingredients = listOf(ingredient("urn:c2pa:first", first))), null))
            }
        assertEquals(Verdict.DECLARED, samples.read(file).verdict)
        file[file.size - 6]++
        assertTrue(samples.read(file).card("credential-broken").observation.contains("文件内容和签名时不一样了"))
    }

    @Test
    fun `去掉的区间比凭证长，就是有人想在里面夹带内容`() {
        val file = samples.embed(Samples.jpeg(), 2, { CredentialSamples.app11(it) + Samples.segment(0xEF, ByteArray(40)) }) { listOf(samples.manifest(Draft(), it)) }
        assertTrue(samples.read(file).card("credential-broken").observation.contains("凭证后面夹着没有签名的内容"))
    }

    @Test
    fun `JPEG按段核对，重启标记的两种列法都认`() {
        val start = byteArrayOf(-1, 0xD8.toByte())
        val table = Samples.segment(0xDB, ByteArray(65))
        val scan = Samples.segment(0xDA, ByteArray(6)) + byteArrayOf(1, 2)
        val mark = byteArrayOf(-1, 0xD0.toByte())
        val more = byteArrayOf(3, 4)
        val end = byteArrayOf(-1, 0xD9.toByte())
        fun sign(vararg parts: Map<String, Any>): ByteArray {
            val boxes = listOf(part("SOI", start), mapOf("names" to listOf("C2PA"), "hash" to ByteArray(1))) + parts
            return start + CredentialSamples.app11(CredentialSamples.store(listOf(samples.manifest(Draft(), "c2pa.hash.boxes" to mapOf("alg" to "sha256", "boxes" to boxes))))) + table + scan + mark + more + end
        }
        val official = sign(part("DQT", table), part("SOS", scan + mark + more), part("RST0", mark), part("EOI", end))
        val written = sign(part("DQT", table), part("SOS", scan), part("RST0", mark + more), part("EOI", end))
        for (file in listOf(official, written)) {
            assertEquals(Verdict.DECLARED, samples.read(file).verdict)
            assertTrue(samples.read(file + 0).card("credential-broken").observation.contains("文件后面多出了没有签名的内容"))
            file[file.size - 3]++
            assertTrue(samples.read(file).card("credential-broken").observation.contains("文件内容和签名时不一样了"))
        }
        val partly = sign(part("DQT", ByteArray(0)) + ("excluded" to true), part("SOS", scan + mark + more), part("RST0", mark), part("EOI", end))
        assertTrue(samples.read(partly).details().contains("文件内容：没有核对（凭证写明有几段不在核对范围里）"))
    }

    @Test
    fun `PNG按段核对，几段可以合在一起算`() {
        val png = Samples.png()
        val head = png.copyOf(33)
        val rest = png.copyOfRange(33, png.size)
        val boxes = listOf(mapOf("names" to listOf("PNGh", "IHDR"), "hash" to sha256(head)), mapOf("names" to listOf("C2PA"), "hash" to ByteArray(1)), mapOf("names" to listOf("IDAT", "IEND"), "hash" to sha256(rest)))
        val file = head + Samples.chunk("caBX", CredentialSamples.store(listOf(samples.manifest(Draft(), "c2pa.hash.boxes" to mapOf("alg" to "sha256", "boxes" to boxes))))) + rest
        assertEquals(Verdict.DECLARED, samples.read(file).verdict)
        file[file.size - 14]++
        assertTrue(samples.read(file).card("credential-broken").observation.contains("文件内容和签名时不一样了"))
    }

    @Test
    fun `凭证拆成两处，夹在中间的图像没有人管，所以不认`() {
        val png = Samples.png()
        val (head, rest) = png.copyOf(33) to png.copyOfRange(33, png.size)
        val boxes = listOf(mapOf("names" to listOf("PNGh", "IHDR"), "hash" to sha256(head)), mapOf("names" to listOf("C2PA"), "hash" to ByteArray(1)), mapOf("names" to listOf("IDAT", "IEND"), "hash" to sha256(rest)))
        val store = Samples.chunk("caBX", CredentialSamples.store(listOf(samples.manifest(Draft(), "c2pa.hash.boxes" to mapOf("alg" to "sha256", "boxes" to boxes)))))
        val reading = samples.read(head + store + Samples.chunk("IDAT", "换上去的图像".toByteArray()) + store + rest)
        assertTrue(reading.card("credential-broken").observation.contains("凭证被拆成了几处"))
        assertEquals(Verdict.CLUES, reading.verdict)
    }

    private fun part(name: String, bytes: ByteArray): Map<String, Any> = mapOf("names" to listOf(name), "hash" to sha256(bytes))

    @Test
    fun `MP4按盒子核对，盒子内容和位置都算在内`() {
        fun hashed(file: ByteArray): Map<String, Any?> = mapOf("alg" to "sha256", "exclusions" to RULES, "hash" to rootHash(file) { type -> type == "uuid" || type == "ftyp" })
        val file = samples.mp4(binding = ::hashed)
        assertEquals(Verdict.DECLARED, samples.read(file).verdict)
        file[file.size - 100]++
        assertTrue(samples.read(file).card("credential-broken").observation.contains("文件内容和签名时不一样了"))
    }

    @Test
    fun `视频数据切成小块时，从小块一层层算回凭证里存的那一层`() {
        fun hashed(file: ByteArray): Map<String, Any?> {
            val payload = file.copyOfRange(file.size - 4096 + 8, file.size)
            val (a, b, c) = payload.toList().chunked(1500).map { sha256(it.toByteArray()) }
            val tree = mapOf("uniqueId" to 1, "localId" to 1, "count" to 3, "fixedBlockSize" to 1500, "hashes" to listOf(sha256(a + b), c))
            val rules = RULES + mapOf("xpath" to "/mdat", "subset" to listOf(mapOf("offset" to 16, "length" to 0)))
            return mapOf("alg" to "sha256", "exclusions" to rules, "merkle" to listOf(tree), "hash" to rootHash(file, partly = "mdat") { type -> type == "uuid" || type == "ftyp" })
        }
        val file = samples.mp4(binding = ::hashed)
        assertEquals(Verdict.DECLARED, samples.read(file).verdict)
        file[file.size - 100]++
        assertTrue(samples.read(file).card("credential-broken").observation.contains("文件内容和签名时不一样了"))
    }

    @Test
    fun `随应用带着的官方名单读得出来`() {
        val official = TrustLists.OFFICIAL
        assertEquals(38, official.signers.size)
        assertEquals(26, official.timeStampers.size)
        // 除了开头的说明，名单要和官方发布的一个字节都不差。
        for ((name, digest) in OFFICIAL) {
            val text = checkNotNull(javaClass.getResource("/c2pa/$name")).readBytes()
            val start = String(text, Charsets.ISO_8859_1).indexOf("Subject\t")
            assertArrayEquals(digest.hexToByteArray(), sha256(text.copyOfRange(start, text.size)))
        }
    }

    /** 签名在清单末尾，后面只剩图像数据。 */
    private fun lastSignatureByte(file: ByteArray): Int = file.size - (Samples.jpeg().size - 2) - 1

    /** 照规范 9.3 自己算一遍：没有整个去掉的盒子，先算 8 个字节的位置，再算内容。 */
    private fun rootHash(file: ByteArray, partly: String? = null, skip: (String) -> Boolean): ByteArray {
        var all = ByteArray(0)
        var at = 0
        while (at < file.size) {
            val size = ByteBuffer.wrap(file, at, 4).int
            val type = String(file, at + 4, 4, Charsets.ISO_8859_1)
            if (!skip(type)) all += ByteBuffer.allocate(8).putLong(at.toLong()).array() + file.copyOfRange(at, if (type == partly) at + 16 else at + size)
            at += size
        }
        return sha256(all)
    }

    private companion object {
        val RULES: List<Map<String, Any?>> =
            listOf(mapOf("xpath" to "/uuid", "data" to listOf(mapOf("offset" to 8, "value" to CredentialSamples.UUID))), mapOf("xpath" to "/ftyp", "length" to null, "exact" to null))
        val OFFICIAL =
            mapOf(
                "C2PA-TRUST-LIST.pem" to "95df1be27ad4a45f498855baadd2050de1e3e0aa04ed2a23fc3ff79c60fa4ca3",
                "C2PA-TSA-TRUST-LIST.pem" to "619fc492f0784279d4b13894fadba0ff3c37b734e3d80e28e84774acd332b938",
            )
    }
}
