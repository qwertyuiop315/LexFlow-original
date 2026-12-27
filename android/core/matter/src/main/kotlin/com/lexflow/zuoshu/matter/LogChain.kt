package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.model.Timestamp
import java.security.MessageDigest
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * 一条存档记录。每条都带着前一条的指纹，中间改动或删除任何一条，后面就都对不上。
 *
 * [payload] 是写入时的原文，核对指纹时用它，不重新编码，这样以后给事件加字段也不影响旧记录。
 */
@Serializable
data class LogRecord(
    val matter: String,
    val sequence: Int,
    val at: Timestamp,
    val payload: String,
    val previous: String,
    val digest: String,
) {
    val event: MatterEvent by lazy { LogChain.decode(payload) }
}

object LogChain {
    const val GENESIS = "0"
    private val JSON =
        Json {
            encodeDefaults = false
            ignoreUnknownKeys = true
            classDiscriminator = "type"
        }

    fun append(matter: String, last: LogRecord?, event: MatterEvent, at: Timestamp): LogRecord {
        val payload = JSON.encodeToString(MatterEvent.serializer(), event)
        val sequence = (last?.sequence ?: 0) + 1
        val previous = last?.digest ?: GENESIS
        return LogRecord(matter, sequence, at, payload, previous, digest(matter, sequence, at, payload, previous))
    }

    /** 返回第一条对不上的记录序号；全部对得上返回空。 */
    fun firstBroken(records: List<LogRecord>): Int? {
        var previous = GENESIS
        records.forEachIndexed { index, record ->
            val expected = digest(record.matter, index + 1, record.at, record.payload, previous)
            if (record.sequence != index + 1 || record.previous != previous || record.digest != expected) return index + 1
            previous = record.digest
        }
        return null
    }

    internal fun decode(payload: String): MatterEvent = JSON.decodeFromString(MatterEvent.serializer(), payload)

    private fun digest(matter: String, sequence: Int, at: Timestamp, payload: String, previous: String): String =
        sha256("$matter\n$sequence\n$at\n$previous\n$payload".toByteArray())
}

fun sha256(bytes: ByteArray): String =
    MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
