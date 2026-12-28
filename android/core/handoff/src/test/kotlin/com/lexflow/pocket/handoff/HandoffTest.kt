package com.lexflow.pocket.handoff

import java.math.BigInteger
import java.security.KeyFactory
import java.security.KeyPair
import java.security.interfaces.ECPublicKey
import java.security.spec.ECPrivateKeySpec
import java.time.Instant
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class HandoffTest {
    private val session = "s-0123456789abcdef"
    private val phone = SealedChannel.newKeyPair()
    private val desktop = SealedChannel.newKeyPair()
    private val phoneSide = SealedChannel.onPhone(session, phone, SealedChannel.encode(desktop.public))
    private val desktopSide = SealedChannel.onDesktop(session, desktop, SealedChannel.encode(phone.public))

    @Test
    fun `两边算出同样的核对码，内容能互相打开`() {
        assertEquals(phoneSide.checkCode, desktopSide.checkCode)
        val text = "【自然人_001】用了我的脸"
        val sealed = phoneSide.seal(Direction.TO_DESKTOP, text.toByteArray())
        assertTrue("密文里看不到原文", "我的脸" !in String(SealedChannel.decode(sealed.ciphertext)))
        assertEquals(text, String(desktopSide.open(Direction.TO_DESKTOP, sealed)))
        assertEquals("可以", String(phoneSide.open(Direction.TO_PHONE, desktopSide.seal(Direction.TO_PHONE, "可以".toByteArray()))))
    }

    @Test
    fun `改动、换方向、换会话、中间人都打不开`() {
        val sealed = phoneSide.seal(Direction.TO_DESKTOP, "内容".toByteArray())
        val bytes = SealedChannel.decode(sealed.ciphertext).also { it[0] = (it[0] + 1).toByte() }
        assertThrows(TamperedException::class.java) { desktopSide.open(Direction.TO_DESKTOP, sealed.copy(ciphertext = SealedChannel.encode(bytes))) }
        assertThrows(TamperedException::class.java) { desktopSide.open(Direction.TO_PHONE, sealed) }
        val other = SealedChannel.onDesktop("s-fedcba9876543210", desktop, SealedChannel.encode(phone.public))
        assertThrows(TamperedException::class.java) { other.open(Direction.TO_DESKTOP, sealed) }
        val middle = SealedChannel.onDesktop(session, SealedChannel.newKeyPair(), SealedChannel.encode(phone.public))
        assertThrows(TamperedException::class.java) { middle.open(Direction.TO_DESKTOP, sealed) }
        assertNotEquals("核对码也对不上（万分之一的巧合除外）", phoneSide.checkCode + middle.checkCode, phoneSide.checkCode + phoneSide.checkCode)
    }

    @Test
    fun `伪造的公钥会被拒绝`() {
        val raw = SealedChannel.decode(SealedChannel.encode(desktop.public)).also { it[64] = (it[64] + 1).toByte() }
        assertThrows(IllegalArgumentException::class.java) { SealedChannel.decodePublicKey(SealedChannel.encode(raw)) }
        assertThrows(IllegalArgumentException::class.java) { SealedChannel.decodePublicKey("AAAA") }
    }

    @Test
    fun `二维码能还原，过期或不安全的会说明原因`() {
        val now = Instant.ofEpochSecond(1_800_000_000)
        val pairing = Pairing(address("https://desk.example.com"), session, SealedChannel.encode(desktop.public), now.plusSeconds(300))
        assertEquals(pairing, Pairing.parse(pairing.encode(), now).getOrThrow())
        fun reason(text: String, at: Instant = now) = Pairing.parse(text, at).exceptionOrNull()?.message
        assertEquals("二维码已经过期，请在电脑上刷新", reason(pairing.encode(), now.plusSeconds(301)))
        assertEquals("二维码里的地址不安全", reason(pairing.encode().replace("https", "http")))
        assertEquals("这不是 LexFlow 的移交二维码", reason("https://example.com"))
        assertTrue(Pairing.parse(pairing.copy(server = address("http://192.168.1.8:8000")).encode(), now).isSuccess)
    }

    @Test
    fun `公网地址必须加密，局域网可以不加密`() {
        assertEquals("https://desk.example.com", address("https://desk.example.com/").url)
        assertNull(ServerAddress.parse("http://desk.example.com"))
        assertNull("地址里不能夹带账号", ServerAddress.parse("https://a:b@desk.example.com"))
        assertNull(ServerAddress.parse("随便写的"))
        assertNull("192.168 开头的域名不是局域网地址", ServerAddress.parse("http://192.168.1.8.example.com"))
        address("http://10.0.2.2:8000")
    }

    @Test
    fun `没另外加密的内容，只走https或者本机`() {
        assertEquals(listOf(true, true, false), listOf("https://desk.example.com", "http://127.0.0.1:8000", "http://192.168.1.8:8000").map { address(it).encrypted })
    }

    private fun address(text: String) = checkNotNull(ServerAddress.parse(text))

    /** 与网页端 frontend/tests 用同一组数据，保证两种实现算出的结果一样。 */
    @Test
    fun `和网页端的实现对得上`() {
        val vector = Json.parseToJsonElement(checkNotNull(javaClass.getResource("/handoff-vector.json")).readText()).jsonObject
        fun text(key: String) = vector.getValue(key).jsonPrimitive.content
        val public = SealedChannel.decodePublicKey(text("phone_public")) as ECPublicKey
        val private = KeyFactory.getInstance("EC").generatePrivate(ECPrivateKeySpec(BigInteger(text("phone_private_hex"), 16), public.params))
        val channel = SealedChannel.onPhone(text("session"), KeyPair(public, private), text("desktop_public"))
        assertEquals(text("check_code"), channel.checkCode)
        val sealed = channel.seal(Direction.TO_DESKTOP, text("plaintext").toByteArray(), SealedChannel.decode(text("nonce")))
        assertEquals(text("ciphertext"), sealed.ciphertext)
        val file = channel.sealFile(text("file_material"), SealedChannel.decode(text("file_content")), SealedChannel.decode(text("file_nonce")))
        assertEquals("原文件：随机数接在密文前面", text("file_nonce") + text("file_ciphertext"), SealedChannel.encode(file))
    }
}
