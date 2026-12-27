package com.lexflow.zuoshu.handoff

import com.lexflow.zuoshu.model.Timestamp
import java.net.URI
import java.time.Instant

/** 二维码里的内容：把材料交到哪里、用哪把公钥加密、什么时候失效。 */
data class Pairing(val server: String, val session: String, val desktopKey: String, val expiresAt: Timestamp) {
    fun encode(): String = "zuoshu://handoff?v=1&s=$server&i=$session&k=$desktopKey&e=${expiresAt.epochSecond}"

    companion object {
        private val SESSION = Regex("""[A-Za-z0-9_-]{16,64}""")

        /** 扫到的内容不可信，逐项检查；不合格返回说明。 */
        fun parse(text: String, now: Timestamp): Result<Pairing> =
            runCatching {
                require(text.startsWith("zuoshu://handoff?")) { "这不是作数的移交二维码" }
                val fields = text.substringAfter('?').split('&').associate { it.substringBefore('=') to it.substringAfter('=', "") }
                require(fields["v"] == "1") { "二维码的版本不支持，请更新应用" }
                val server = fields["s"].orEmpty().trimEnd('/')
                val uri = URI(server)
                val local = uri.host in LOCAL_HOSTS || PRIVATE_ADDRESS.matches(uri.host.orEmpty())
                require(uri.host != null && uri.userInfo == null && (uri.scheme == "https" || uri.scheme == "http" && local)) { "二维码里的地址不安全" }
                val session = fields["i"].orEmpty()
                require(SESSION.matches(session)) { "二维码不完整" }
                val key = fields["k"].orEmpty()
                SealedChannel.decodePublicKey(key)
                val expiresAt = Instant.ofEpochSecond(fields["e"].orEmpty().toLongOrNull() ?: 0)
                require(now < expiresAt) { "二维码已经过期，请在电脑上刷新" }
                Pairing(server, session, key, expiresAt)
            }

        private val LOCAL_HOSTS = setOf("localhost", "127.0.0.1", "10.0.2.2")

        /** 同一个局域网里的电脑可以用 http，内容本身已经端到端加密。 */
        private val PRIVATE_ADDRESS = Regex("""(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}""")
    }
}
