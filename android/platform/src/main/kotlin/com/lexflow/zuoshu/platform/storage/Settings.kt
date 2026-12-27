package com.lexflow.zuoshu.platform.storage

import com.lexflow.zuoshu.matter.Author
import javax.crypto.AEADBadTagException
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** 用户的选择。所有会主动运行或联网的功能，默认都是关的。 */
@Serializable
data class Settings(
    /** 截了聊天图就看看里面有没有别人答应的事。 */
    val watchScreenshots: Boolean = false,
    /** 从通知里留意到账和对方的回复。 */
    val watchNotifications: Boolean = false,
    /** 允许把脱敏后的文字发给云端大模型润色。 */
    val cloudAssist: Boolean = false,
    /** 帮手用的电脑或服务器地址。 */
    val server: String? = null,
    /** 聊天文字里哪个昵称是自己，选过一次就记住。 */
    val myNames: Set<String> = emptySet(),
    val name: String? = null,
    val contact: String? = null,
    val address: String? = null,
    /** 截图识别到第几张了，只往后看新的。 */
    val lastScreenshot: Long = 0,
) {
    val author: Author get() = Author(name, contact, address)
}

/** 加密保存的小块内容，按名字存取。用旧钥匙加密的当作没有。 */
class NoteStore(private val notes: NoteDao, private val box: SecretBox) {
    fun <T> watch(key: String, serializer: KSerializer<T>): Flow<T?> = notes.watch(key).map { row -> row?.let { decode(it, serializer) } }

    suspend fun <T> get(key: String, serializer: KSerializer<T>): T? = notes.get(key)?.let { decode(it, serializer) }

    /** 名字以 [prefix] 开头的全部内容。 */
    suspend fun <T> all(prefix: String, serializer: KSerializer<T>): List<T> = notes.startingWith(prefix).mapNotNull { decode(it, serializer) }

    suspend fun <T> put(key: String, serializer: KSerializer<T>, value: T) =
        notes.put(NoteRow(key, box.seal(JSON.encodeToString(serializer, value).toByteArray(), key)))

    suspend fun delete(key: String) = notes.delete(key)

    private fun <T> decode(row: NoteRow, serializer: KSerializer<T>): T? =
        try {
            JSON.decodeFromString(serializer, box.open(row.content, row.key).decodeToString())
        } catch (_: AEADBadTagException) {
            null
        }

    private companion object {
        val JSON = Json { ignoreUnknownKeys = true }
    }
}

class SettingsStore(private val notes: NoteStore) {
    private val writing = Mutex()

    val settings: Flow<Settings> = notes.watch(KEY, Settings.serializer()).map { it ?: Settings() }

    suspend fun current(): Settings = settings.first()

    suspend fun update(change: (Settings) -> Settings) = writing.withLock { notes.put(KEY, Settings.serializer(), change(current())) }

    private companion object {
        const val KEY = "settings"
    }
}
