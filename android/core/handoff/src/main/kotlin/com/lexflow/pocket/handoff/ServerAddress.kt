package com.lexflow.pocket.handoff

import java.net.URI

/**
 * 服务器地址。公网必须用 https；同一个局域网里允许 http，因为移交的内容本身已经端到端加密。
 *
 * 云端润色和更新法规库的内容没有另外加密，只能走 [encrypted] 的地址，免得同一个 Wi-Fi 里的人偷看、调包。
 */
@JvmInline
value class ServerAddress private constructor(val url: String) {
    /** 路上有加密，或者根本不出这台设备。 */
    val encrypted: Boolean get() = url.startsWith("https://") || URI(url).host in LOCAL_HOSTS

    companion object {
        private val LOCAL_HOSTS = setOf("localhost", "127.0.0.1", "10.0.2.2")
        private val PRIVATE_ADDRESS = Regex("""(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}""")

        /** 地址不完整、带账号密码，或者公网却没有加密的，返回空。 */
        fun parse(text: String): ServerAddress? {
            val uri = runCatching { URI(text.trim().trimEnd('/')) }.getOrNull() ?: return null
            val host = uri.host ?: return null
            val nearby = host in LOCAL_HOSTS || PRIVATE_ADDRESS.matches(host)
            val secure = uri.scheme == "https" || uri.scheme == "http" && nearby
            return if (secure && uri.userInfo == null && uri.query == null && uri.fragment == null) ServerAddress(uri.toString()) else null
        }
    }
}
