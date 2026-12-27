package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.file.BadFile
import java.math.BigInteger
import java.security.GeneralSecurityException
import java.security.InvalidKeyException
import java.security.KeyFactory
import java.security.NoSuchAlgorithmException
import java.security.PublicKey
import java.security.Signature
import java.security.SignatureException
import java.security.cert.X509Certificate
import java.security.spec.MGF1ParameterSpec
import java.security.spec.PSSParameterSpec
import java.security.spec.RSAPublicKeySpec
import java.time.Instant

/** 清单上的签名，格式是 COSE_Sign1（RFC 9052）：受保护的头、不受保护的头、空着的内容和签名。 */
internal class Cose(box: ByteArray) {
    private val parts = Cbor.decode(box) as? List<*> ?: throw BadFile("签名的结构不对")
    private val sealed = parts.getOrNull(0) as? ByteArray ?: throw BadFile("签名的结构不对")
    private val signature = parts.getOrNull(3) as? ByteArray ?: throw BadFile("签名的结构不对")
    private val sealedHeader = Cbor.decode(sealed)
    private val openHeader = parts[1]

    /** 签名证书在最前面，后面是逐级签发它的机构。33 是 RFC 9360 给证书链定的编号，早期工具写的是名字。 */
    val chain: List<X509Certificate> =
        listOf(sealedHeader, openHeader).flatMap { header -> listOf(header[33L], header["x5chain"]) }.firstOrNull { it != null }.let { it as? List<*> ?: listOf(it) }
            .map { TrustList.certificate(it as? ByteArray ?: throw BadFile("签名里没有证书")) }
            .ifEmpty { throw BadFile("签名里没有证书") }

    fun verify(claim: ByteArray): Check {
        val number = sealedHeader.number(1L)
        val algorithm = Algorithm.entries.firstOrNull { it.number == number } ?: return Check.unchecked("用的是不认识的签名算法（编号 $number）")
        return try {
            val verifier = algorithm.open()
            verifier.initVerify(algorithm.key(chain.first().publicKey))
            verifier.update(signed("Signature1", claim))
            if (verifier.verify(algorithm.arrange(signature))) Check.MATCH else Check.mismatch("签名和内容对不上")
        } catch (_: NoSuchAlgorithmException) {
            Check.unchecked("这台手机验不了 ${algorithm.name} 签名")
        } catch (_: SignatureException) {
            Check.mismatch("签名的格式不对")
        } catch (_: GeneralSecurityException) {
            Check.unchecked("证书里的公钥和签名算法配不上")
        }
    }

    /** 时间戳盖在签名上（新写法）或者盖在声明上（旧写法）。没有、验不过或者盖章的机构不在名单里，都当作没有。 */
    fun signedAt(claim: ByteArray): Instant? =
        stamp("sigTst2")?.let { TimeStamp.verify(it, Cbor.bytes(signature)) } ?: stamp("sigTst")?.let { TimeStamp.verify(it, signed("CounterSignature", claim)) }

    val stamped: Boolean = stamp("sigTst2") != null || stamp("sigTst") != null

    private fun stamp(name: String): ByteArray? = openHeader[name].list("tstTokens").singleOrNull().bytes("val")

    /** 实际被签名的内容：用途、受保护的头、一个空字节串，然后才是声明本身。 */
    private fun signed(purpose: String, claim: ByteArray): ByteArray =
        byteArrayOf(0x84.toByte()) + Cbor.text(purpose) + Cbor.bytes(sealed) + Cbor.bytes(ByteArray(0)) + Cbor.bytes(claim)

    /** 规范 13.2 允许的算法，编号由 IANA 的 COSE 登记表规定。 */
    private enum class Algorithm(val number: Long, private val jvm: String, private val bits: Int) {
        ES256(-7, "SHA256withECDSA", 256),
        ES384(-35, "SHA384withECDSA", 384),
        ES512(-36, "SHA512withECDSA", 512),
        PS256(-37, "", 256),
        PS384(-38, "", 384),
        PS512(-39, "", 512),
        EdDSA(-8, "Ed25519", 512),
        ;

        fun open(): Signature = if (jvm.isEmpty()) pss() else Signature.getInstance(jvm)

        /** RSA-PSS 在安卓和电脑上的 Java 里名字不一样，参数是一样的。 */
        private fun pss(): Signature {
            val verifier =
                try {
                    Signature.getInstance("SHA${bits}withRSA/PSS")
                } catch (_: NoSuchAlgorithmException) {
                    Signature.getInstance("RSASSA-PSS")
                }
            return verifier.apply { setParameter(PSSParameterSpec("SHA-$bits", "MGF1", MGF1ParameterSpec("SHA-$bits"), bits / 8, 1)) }
        }

        /** 有的证书把公钥标成「只用于 PSS」，安卓认不出来，所以取出两个数重新拼成普通的 RSA 公钥。 */
        fun key(key: PublicKey): PublicKey {
            if (jvm.isNotEmpty()) return key
            val body = Der.parse(key.encoded)
            if (!body[0][0].oid.startsWith(RSA)) throw InvalidKeyException()
            val numbers = Der.parse(body[1].content.drop(1).toByteArray())
            return KeyFactory.getInstance("RSA").generatePublic(RSAPublicKeySpec(numbers[0].number, numbers[1].number))
        }

        /** 椭圆曲线签名是两个数。COSE 直接首尾相接，Java 要的是 DER 格式。 */
        fun arrange(signature: ByteArray): ByteArray {
            if (!jvm.endsWith("ECDSA") || signature.size % 2 != 0) return signature
            val body = listOf(signature.copyOfRange(0, signature.size / 2), signature.copyOfRange(signature.size / 2, signature.size)).map(::integer).reduce(ByteArray::plus)
            return byteArrayOf(Der.SEQUENCE.toByte()) + size(body.size) + body
        }

        private fun integer(value: ByteArray): ByteArray = BigInteger(1, value).toByteArray().let { byteArrayOf(0x02) + size(it.size) + it }

        private fun size(size: Int): ByteArray = if (size < 0x80) byteArrayOf(size.toByte()) else byteArrayOf(0x81.toByte(), size.toByte())

        private companion object {
            /** 普通 RSA 和「只用于 PSS」的公钥编号都在这一节下面。 */
            const val RSA = "1.2.840.113549.1.1."
        }
    }
}
