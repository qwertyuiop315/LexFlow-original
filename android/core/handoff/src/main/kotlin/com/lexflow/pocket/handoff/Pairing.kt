package com.lexflow.pocket.handoff

import com.lexflow.pocket.model.Timestamp
import java.time.Instant

/** 二维码里的内容：把材料交到哪里、用哪把公钥加密、什么时候失效。 */
data class Pairing(val server: ServerAddress, val session: String, val desktopKey: String, val expiresAt: Timestamp) {
    fun encode(): String = "$PREFIX&s=${server.url}&i=$session&k=$desktopKey&e=${expiresAt.epochSecond}"

    companion object {
        private const val SCHEME = "lexflow://handoff?"
        private const val PREFIX = "${SCHEME}v=1"
        private val SESSION = Regex("""[A-Za-z0-9_-]{16,64}""")

        /** 扫到的内容不可信，逐项检查；不合格时说明原因。 */
        fun parse(text: String, now: Timestamp): Result<Pairing> =
            runCatching {
                require(text.startsWith(SCHEME)) { "这不是 LexFlow 的移交二维码" }
                val fields = text.substringAfter('?').split('&').associate { it.substringBefore('=') to it.substringAfter('=', "") }
                require(fields["v"] == "1") { "二维码的版本不支持，请更新应用" }
                val server = requireNotNull(ServerAddress.parse(fields["s"].orEmpty())) { "二维码里的地址不安全" }
                val session = fields["i"].orEmpty()
                require(SESSION.matches(session)) { "二维码不完整" }
                val key = fields["k"].orEmpty()
                SealedChannel.decodePublicKey(key)
                val expiresAt = Instant.ofEpochSecond(fields["e"].orEmpty().toLongOrNull() ?: 0)
                require(now < expiresAt) { "二维码已经过期，请在电脑上刷新" }
                Pairing(server, session, key, expiresAt)
            }
    }
}
