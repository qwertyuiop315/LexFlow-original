package com.lexflow.pocket.handoff

import java.math.BigInteger
import java.security.AlgorithmParameters
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.PublicKey
import java.security.SecureRandom
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.ECParameterSpec
import java.security.spec.ECPoint
import java.security.spec.ECPublicKeySpec
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec
import kotlinx.serialization.Serializable

/** 加密后的一包内容。服务器只能看到这些，看不到明文。 */
@Serializable
data class Sealed(val nonce: String, val ciphertext: String)

/** 密文被改过、密钥不对，或者被人重放到另一次移交里。 */
class TamperedException : Exception("内容校验没有通过，可能被改动过")

enum class Direction(internal val label: String) { TO_DESKTOP("phone-to-desktop"), TO_PHONE("desktop-to-phone") }

/**
 * 手机和电脑之间的端到端加密通道。
 *
 * 电脑在网页里生成一次性密钥对，公钥放进二维码；手机扫码后用自己的一次性私钥做 ECDH，
 * 经 HKDF 分别得到两个方向的 AES-256 密钥。公钥只通过屏幕传递，服务器只转发密文，
 * 既看不到内容，也换不掉公钥。双方屏幕上还会显示同一组核对码。
 */
class SealedChannel private constructor(private val session: String, secret: ByteArray, transcript: ByteArray) {
    private val keys = Direction.entries.associateWith { hkdf(secret, transcript, "lexflow-handoff/${it.label}", KEY_BYTES) }
    private val fileKey = hkdf(secret, transcript, "lexflow-handoff/file", KEY_BYTES)

    /** 两边屏幕显示的四位核对码，一样才说明没有被人插在中间。 */
    val checkCode: String =
        (BigInteger(1, hkdf(secret, transcript, "lexflow-handoff/check", 4)).mod(BigInteger.valueOf(10_000))).toString().padStart(4, '0')

    fun seal(direction: Direction, plaintext: ByteArray, nonce: ByteArray = randomBytes(NONCE_BYTES)): Sealed =
        Sealed(encode(nonce), encode(cipher(Cipher.ENCRYPT_MODE, direction, nonce).doFinal(plaintext)))

    fun open(direction: Direction, sealed: Sealed): ByteArray =
        try {
            cipher(Cipher.DECRYPT_MODE, direction, decode(sealed.nonce)).doFinal(decode(sealed.ciphertext))
        } catch (_: GeneralSecurityException) {
            throw TamperedException()
        } catch (_: IllegalArgumentException) {
            // 连编码都不对。
            throw TamperedException()
        }

    /** 原文件单独加密，返回随机数和密文连在一起的一段。 */
    fun sealFile(material: String, content: ByteArray, nonce: ByteArray = randomBytes(NONCE_BYTES)): ByteArray =
        nonce + cipher(Cipher.ENCRYPT_MODE, fileKey, "file/$material", nonce).doFinal(content)

    private fun cipher(mode: Int, direction: Direction, nonce: ByteArray): Cipher = cipher(mode, keys.getValue(direction), direction.label, nonce)

    private fun cipher(mode: Int, key: ByteArray, place: String, nonce: ByteArray): Cipher =
        Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(mode, SecretKeySpec(key, "AES"), GCMParameterSpec(TAG_BITS, nonce))
            // 会话号和用途也纳入校验，密文换个地方就打不开。
            updateAAD("$session/$place".toByteArray())
        }

    companion object {
        private const val KEY_BYTES = 32
        private const val NONCE_BYTES = 12
        private const val TAG_BITS = 128
        private const val POINT_BYTES = 65
        private const val CURVE = "secp256r1"

        fun newKeyPair(): KeyPair =
            KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec(CURVE), SecureRandom()) }.generateKeyPair()

        /** 手机这一侧建立通道。[desktopKey] 来自二维码。 */
        fun onPhone(session: String, phone: KeyPair, desktopKey: String): SealedChannel =
            create(session, phone, desktopKey, phoneKey = encode(phone.public), desktopKey = desktopKey)

        /** 电脑这一侧。正式环境由网页里的 WebCrypto 完成，这里供测试和核对两端实现。 */
        fun onDesktop(session: String, desktop: KeyPair, phoneKey: String): SealedChannel =
            create(session, desktop, phoneKey, phoneKey = phoneKey, desktopKey = encode(desktop.public))

        private fun create(session: String, own: KeyPair, peer: String, phoneKey: String, desktopKey: String): SealedChannel {
            val secret =
                KeyAgreement.getInstance("ECDH").run {
                    init(own.private)
                    doPhase(decodePublicKey(peer), true)
                    generateSecret()
                }
            return SealedChannel(session, secret, "$session|$phoneKey|$desktopKey".toByteArray())
        }

        /** 未压缩的椭圆曲线点（65 字节），与网页端 WebCrypto 的 raw 格式一致。 */
        fun encode(key: PublicKey): String {
            val point = (key as ECPublicKey).w
            return encode(byteArrayOf(4) + point.affineX.fixed() + point.affineY.fixed())
        }

        fun decodePublicKey(encoded: String): PublicKey {
            val raw = decode(encoded)
            require(raw.size == POINT_BYTES && raw[0] == 4.toByte()) { "公钥格式不对" }
            val parameters =
                AlgorithmParameters.getInstance("EC").run {
                    init(ECGenParameterSpec(CURVE))
                    getParameterSpec(ECParameterSpec::class.java)
                }
            val point = ECPoint(BigInteger(1, raw.copyOfRange(1, 33)), BigInteger(1, raw.copyOfRange(33, POINT_BYTES)))
            require(onCurve(point, parameters)) { "公钥不在曲线上" }
            return KeyFactory.getInstance("EC").generatePublic(ECPublicKeySpec(point, parameters))
        }

        /** 不检查的话，对方可以用伪造的点套出私钥信息。 */
        private fun onCurve(point: ECPoint, parameters: ECParameterSpec): Boolean {
            val curve = parameters.curve
            val p = (curve.field as java.security.spec.ECFieldFp).p
            val x = point.affineX
            val right = x.modPow(BigInteger.valueOf(3), p).add(curve.a.multiply(x)).add(curve.b).mod(p)
            return x < p && point.affineY < p && point.affineY.modPow(BigInteger.valueOf(2), p) == right
        }

        internal fun hkdf(secret: ByteArray, salt: ByteArray, info: String, length: Int): ByteArray {
            fun hmac(key: ByteArray, data: ByteArray) = Mac.getInstance("HmacSHA256").run {
                init(SecretKeySpec(key, "HmacSHA256"))
                doFinal(data)
            }
            val seed = hmac(salt, secret)
            var block = ByteArray(0)
            var output = ByteArray(0)
            var counter = 1
            while (output.size < length) {
                block = hmac(seed, block + info.toByteArray() + counter.toByte())
                output += block
                counter++
            }
            return output.copyOf(length)
        }

        private fun randomBytes(size: Int) = ByteArray(size).also(SecureRandom()::nextBytes)

        fun encode(bytes: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)

        fun decode(text: String): ByteArray = Base64.getUrlDecoder().decode(text)

        private fun BigInteger.fixed(): ByteArray {
            val bytes = toByteArray().dropWhile { it == 0.toByte() }.toByteArray()
            return ByteArray(32 - bytes.size) + bytes
        }
    }
}
