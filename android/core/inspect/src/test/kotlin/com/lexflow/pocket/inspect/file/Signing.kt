package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.file.c2pa.TrustList
import java.math.BigInteger
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.MessageDigest
import java.security.NoSuchAlgorithmException
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.security.spec.MGF1ParameterSpec
import java.security.spec.PSSParameterSpec
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Base64

/** 现场生成密钥和证书，给测试文件签名。证书和时间戳的结构照 RFC 5280 和 RFC 3161 手写。 */
internal object Signing {
    private const val CLAIM_SIGNING = "1.3.6.1.4.1.62558.2.1"
    private const val TIME_STAMPING = "1.3.6.1.5.5.7.3.8"
    private val TIME = DateTimeFormatter.ofPattern("yyyyMMddHHmmss'Z'").withZone(ZoneOffset.UTC)

    fun ec(curve: String): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec(curve)) }.generateKeyPair()

    fun sha256(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)

    fun der(tag: Int, vararg parts: ByteArray): ByteArray {
        val body = parts.fold(ByteArray(0), ByteArray::plus)
        val size =
            when {
                body.size < 0x80 -> byteArrayOf(body.size.toByte())
                body.size < 0x100 -> byteArrayOf(0x81.toByte(), body.size.toByte())
                else -> byteArrayOf(0x82.toByte(), (body.size shr 8).toByte(), body.size.toByte())
            }
        return byteArrayOf(tag.toByte()) + size + body
    }

    private fun oid(text: String): ByteArray {
        val parts = text.split('.').map { it.toLong() }
        val numbers = listOf(parts[0] * 40 + parts[1]) + parts.drop(2)
        return der(0x06, numbers.flatMap { number -> generateSequence(number) { it shr 7 }.takeWhile { it > 0 }.toList().ifEmpty { listOf(0L) }.reversed().let { seven -> seven.mapIndexed { i, part -> ((part and 0x7F) or if (i < seven.size - 1) 0x80 else 0).toByte() } } }.toByteArray())
    }

    private fun name(organization: String) = der(0x30, der(0x31, der(0x30, oid("2.5.4.10"), der(0x0C, organization.toByteArray()))))

    private val SHA256 = der(0x30, oid("2.16.840.1.101.3.4.2.1"))
    private val ECDSA_SHA256 = der(0x30, oid("1.2.840.10045.4.3.2"))

    private fun ecdsa(key: PrivateKey, body: ByteArray): ByteArray = Signature.getInstance("SHA256withECDSA").apply { initSign(key); update(body) }.sign()

    /** 一家签发证书的机构。 */
    class Authority(private val organization: String = "测试根机构") {
        private val keys = ec("secp256r1")
        val certificate: ByteArray = issue(organization, keys, authority = true)
        val list = TrustList("-----BEGIN CERTIFICATE-----\n${Base64.getMimeEncoder().encodeToString(certificate)}\n-----END CERTIFICATE-----\n")

        fun issue(
            subject: String,
            holder: KeyPair,
            purpose: String = CLAIM_SIGNING,
            from: Instant = Instant.parse("2026-01-01T00:00:00Z"),
            until: Instant = Instant.parse("2027-06-01T00:00:00Z"),
            authority: Boolean = false,
        ): ByteArray {
            val constraint = if (authority) der(0x30, oid("2.5.29.19"), der(0x04, der(0x30, der(0x01, byteArrayOf(-1))))) else der(0x30, oid("2.5.29.37"), der(0x01, byteArrayOf(-1)), der(0x04, der(0x30, oid(purpose))))
            val body =
                der(
                    0x30, der(0xA0, der(0x02, byteArrayOf(2))), der(0x02, BigInteger.valueOf(subject.hashCode().toLong() and 0xFFFFFFF).toByteArray()), ECDSA_SHA256, name(organization),
                    der(0x30, der(0x18, TIME.format(from).toByteArray()), der(0x18, TIME.format(until).toByteArray())), name(subject), holder.public.encoded, der(0xA3, der(0x30, constraint)),
                )
            return der(0x30, body, ECDSA_SHA256, der(0x03, byteArrayOf(0), ecdsa(keys.private, body)))
        }

        /** 盖时间戳：证明 [message] 在 [at] 这个时刻已经有了。 */
        fun stamp(message: ByteArray, at: Instant): ByteArray {
            val holder = ec("secp256r1")
            val certificate = issue("测试时间戳", holder, TIME_STAMPING)
            val info = der(0x30, der(0x02, byteArrayOf(1)), oid("1.2.3.4"), der(0x30, SHA256, der(0x04, sha256(message))), der(0x02, byteArrayOf(9)), der(0x18, TIME.format(at).toByteArray()))
            val attributes = der(0x30, oid("1.2.840.113549.1.9.3"), der(0x31, oid("1.2.840.113549.1.9.16.1.4"))) + der(0x30, oid("1.2.840.113549.1.9.4"), der(0x31, der(0x04, sha256(info))))
            val signer = der(0x30, name(organization), der(0x02, BigInteger.valueOf("测试时间戳".hashCode().toLong() and 0xFFFFFFF).toByteArray()))
            val signature = der(0x30, der(0x02, byteArrayOf(1)), signer, SHA256, der(0xA0, attributes), ECDSA_SHA256, der(0x04, ecdsa(holder.private, der(0x31, attributes))))
            val signed = der(0x30, der(0x02, byteArrayOf(3)), der(0x31, SHA256), der(0x30, oid("1.2.840.113549.1.9.16.1.4"), der(0xA0, der(0x04, info))), der(0xA0, certificate), der(0x31, signature))
            return der(0x30, oid("1.2.840.113549.1.7.2"), der(0xA0, signed))
        }
    }

    /** 各种签名算法：COSE 编号、密钥，以及按 COSE 的格式签出来。 */
    enum class Algorithm(val number: Int, private val key: String, private val jvm: String) {
        ES256(-7, "secp256r1", "SHA256withECDSA"),
        ES384(-35, "secp384r1", "SHA384withECDSA"),
        ES512(-36, "secp521r1", "SHA512withECDSA"),
        PS256(-37, "RSA", "RSASSA-PSS"),
        EdDSA(-8, "Ed25519", "Ed25519"),
        ;

        fun keys(): KeyPair =
            when (key) {
                "RSA" -> KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
                "Ed25519" -> KeyPairGenerator.getInstance(key).generateKeyPair()
                else -> ec(key)
            }

        fun sign(key: PrivateKey, body: ByteArray): ByteArray {
            val signature = if (jvm == "RSASSA-PSS") pss() else Signature.getInstance(jvm)
            if (jvm == "RSASSA-PSS") signature.setParameter(PSSParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec("SHA-256"), 32, 1))
            val signed = signature.apply { initSign(key); update(body) }.sign()
            return if (jvm.endsWith("ECDSA")) plain(signed, mapOf(ES256 to 32, ES384 to 48, ES512 to 66).getValue(this)) else signed
        }

        /** 这种签名在安卓上叫另一个名字。 */
        private fun pss(): Signature =
            try {
                Signature.getInstance("SHA256withRSA/PSS")
            } catch (_: NoSuchAlgorithmException) {
                Signature.getInstance(jvm)
            }

        /** Java 给的是 DER 里的两个数，COSE 要的是两个定长的数首尾相接。 */
        private fun plain(der: ByteArray, size: Int): ByteArray {
            var at = if (der[1] < 0) 3 else 2
            return List(2) {
                val length = der[at + 1].toInt()
                val number = der.copyOfRange(at + 2, at + 2 + length)
                at += 2 + length
                ByteArray(size) { i -> number.getOrElse(number.size - size + i) { 0 } }
            }.reduce(ByteArray::plus)
        }
    }
}
