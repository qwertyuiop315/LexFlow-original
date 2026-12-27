package com.lexflow.pocket.platform.storage

import com.lexflow.pocket.matter.LogChain
import com.lexflow.pocket.matter.LogRecord
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** 事项存档。只追加事件，状态每次由记录重新推出来；内容加密后才写进数据库。 */
class MatterStore(private val records: RecordDao, private val box: SecretBox, private val clock: () -> Instant) {
    private val writing = Mutex()

    /** 解密过的记录，按指纹记住，列表刷新时不用反复解密。 */
    private val opened = ConcurrentHashMap<String, LogRecord>()

    /** 全部事项，最近有动静的在前。 */
    val matters: Flow<List<Matter>> =
        records.watch()
            .map { rows -> rows.groupBy { it.matter }.map { (id, own) -> Matter.replay(id, own.map(::open)) }.sortedByDescending { it.updatedAt } }
            .distinctUntilChanged()
            .flowOn(Dispatchers.Default)

    fun watch(matter: String): Flow<Matter?> = matters.map { all -> all.find { it.id == matter } }.distinctUntilChanged()

    suspend fun all(): List<Matter> = matters.first()

    suspend fun get(matter: String): Matter? = history(matter).takeIf { it.isNotEmpty() }?.let { Matter.replay(matter, it) }

    /** 新开一件事，返回它的编号。 */
    suspend fun create(vararg events: MatterEvent): String = UUID.randomUUID().toString().also { append(it, *events) }

    /** 同时发生的几件事作为一批写入，要么都成功，要么都不写。 */
    suspend fun append(matter: String, vararg events: MatterEvent) =
        writing.withLock {
            var last = records.of(matter).lastOrNull()?.let(::open)
            val rows =
                events.map { event ->
                    // 数据库里的时间只到毫秒，指纹也按毫秒算，不然存进去再读出来就对不上。
                    val record = LogChain.append(matter, last, event, clock().truncatedTo(ChronoUnit.MILLIS))
                    last = record
                    RecordRow(matter, record.sequence, record.at.toEpochMilli(), box.seal(record.payload.toByteArray(), matter), record.previous, record.digest)
                }
            records.add(rows)
        }

    suspend fun history(matter: String): List<LogRecord> = records.of(matter).map(::open)

    /** 逐条核对存档有没有被改动，返回第一条对不上的序号。 */
    suspend fun firstBroken(matter: String): Int? = LogChain.firstBroken(history(matter))

    suspend fun delete(matter: String) = records.delete(matter)

    private fun open(row: RecordRow): LogRecord =
        opened.getOrPut(row.digest) {
            LogRecord(row.matter, row.sequence, Instant.ofEpochMilli(row.at), box.open(row.payload, row.matter).decodeToString(), row.previous, row.digest)
        }
}
