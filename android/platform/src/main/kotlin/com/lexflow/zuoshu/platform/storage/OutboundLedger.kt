package com.lexflow.zuoshu.platform.storage

import com.lexflow.zuoshu.model.Timestamp
import java.time.Instant
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** 离开过手机的一份内容。原样留底，用户随时能翻看当时到底发了什么。 */
@Serializable
data class OutboundEntry(val at: Timestamp, val action: String, val destination: String, val content: String, val digest: String)

/** 对外账本：所有离开手机的内容和流量都记在这里。 */
class OutboundLedger(private val dao: OutboundDao, private val box: SecretBox, private val clock: () -> Instant) {
    val entries: Flow<List<OutboundEntry>> =
        dao.watch().map { rows -> rows.map { Json.decodeFromString<OutboundEntry>(box.open(it.content, PURPOSE).decodeToString()) } }.flowOn(Dispatchers.Default)

    val traffic: Flow<List<TrafficRow>> = dao.watchTraffic()

    suspend fun record(action: String, destination: String, content: String, digest: String) {
        val now = clock()
        val entry = OutboundEntry(now, action, destination, content, digest)
        dao.add(OutboundRow(at = now.toEpochMilli(), content = box.seal(Json.encodeToString(OutboundEntry.serializer(), entry).toByteArray(), PURPOSE)))
    }

    suspend fun recordTraffic(purpose: String, sent: Long, received: Long, milliseconds: Long, succeeded: Boolean) =
        dao.addTraffic(TrafficRow(at = clock().toEpochMilli(), purpose = purpose, sent = sent, received = received, milliseconds = milliseconds, succeeded = succeeded))

    private companion object {
        const val PURPOSE = "outbound"
    }
}
