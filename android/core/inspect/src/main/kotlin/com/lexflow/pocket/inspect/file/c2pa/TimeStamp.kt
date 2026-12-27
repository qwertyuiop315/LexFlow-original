package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.file.BadFile
import java.security.GeneralSecurityException
import java.security.MessageDigest
import java.security.Signature
import java.security.cert.X509Certificate
import java.time.DateTimeException
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/** 验过的时间戳写的时刻。[listed] 表示盖章的机构在 C2PA 的名单里；不在名单里的，时间只能参考。 */
internal data class Stamp(val time: Instant, val listed: Boolean)

/** RFC 3161 时间戳：由专门的机构签名，证明这份内容在那个时刻已经有了。 */
internal object TimeStamp {
    private const val DIGEST_ATTRIBUTE = "1.2.840.113549.1.9.4"
    private val HASHES = mapOf("2.16.840.1.101.3.4.2.1" to "SHA-256", "2.16.840.1.101.3.4.2.2" to "SHA-384", "2.16.840.1.101.3.4.2.3" to "SHA-512")
    private val TIME = DateTimeFormatter.ofPattern("yyyyMMddHHmmss")

    /** 时间戳要确实盖在 [message] 上，章也要验得过，否则当作没有。 */
    fun verify(token: ByteArray, message: ByteArray, trust: TrustList): Stamp? =
        try {
            open(token, message, trust)
        } catch (_: BadFile) {
            null
        } catch (_: GeneralSecurityException) {
            null
        } catch (_: DateTimeException) {
            null
        }

    private fun open(token: ByteArray, message: ByteArray, trust: TrustList): Stamp? {
        val outer = Der.parse(token)
        // 旧写法存的是机构的整个答复，时间戳在里面第二项；新写法直接存时间戳。
        val signed = (if (outer[0].tag == Der.OBJECT_ID) outer else outer[1])[1][0]
        val info = signed[2][1][0].content
        val certificates = signed.children.filter { it.tag == 0xA0 }.flatMap { it.children }.map { TrustList.certificate(it.whole) }
        val signer = signed[signed.children.size - 1][0]

        val stamp = Der.parse(info)
        val imprint = stamp[2]
        if (!imprint[1].content.contentEquals(hash(imprint[0][0].oid).digest(message))) return null

        val attributes = signer.children.firstOrNull { it.tag == 0xA0 } ?: return null
        val written = attributes.children.firstOrNull { it[0].oid == DIGEST_ATTRIBUTE }?.let { it[1][0].content }
        if (!written.contentEquals(hash(signer[2][0].oid).digest(info))) return null

        val certificate = certificates.firstOrNull { it.serialNumber == signer[1][1].number } ?: return null
        val after = signer.children.dropWhile { it !== attributes }
        if (!signedBy(certificate, signer[2][0].oid, after[1][0].oid, attributes.whole, after[2].content)) return null

        val time = LocalDateTime.parse(String(stamp[4].content, Charsets.US_ASCII).take(14), TIME).toInstant(ZoneOffset.UTC)
        return Stamp(time, trust.covers(path(certificate, certificates), TrustList.TIME_STAMPING, time))
    }

    /** 签的是这组属性的标准编码。存进来时外层换了标签，签名前要换回「集合」。 */
    private fun signedBy(certificate: X509Certificate, hashId: String, keyId: String, attributes: ByteArray, signature: ByteArray): Boolean {
        val key = if (keyId.startsWith("1.2.840.10045.")) "ECDSA" else "RSA"
        val verifier = Signature.getInstance(HASHES.getValue(hashId).replace("-", "") + "with" + key)
        verifier.initVerify(certificate.publicKey)
        verifier.update(attributes.also { it[0] = Der.SET.toByte() })
        return verifier.verify(signature)
    }

    /** 时间戳里的证书没有顺序，从盖章的那张开始，按「谁签发的」一张张往上接。 */
    private fun path(first: X509Certificate, all: List<X509Certificate>): List<X509Certificate> =
        generateSequence(first) { last -> all.firstOrNull { it.subjectX500Principal == last.issuerX500Principal && it != last } }.take(all.size).toList()

    private fun hash(id: String): MessageDigest = MessageDigest.getInstance(HASHES[id] ?: throw BadFile("不认识的哈希算法"))
}
