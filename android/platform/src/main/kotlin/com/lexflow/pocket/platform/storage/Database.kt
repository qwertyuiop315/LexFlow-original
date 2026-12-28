package com.lexflow.pocket.platform.storage

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import kotlinx.coroutines.flow.Flow

/** 一条事件记录。[payload] 是密文，[digest] 是明文时的指纹。 */
@Entity(tableName = "records", primaryKeys = ["matter", "sequence"])
class RecordRow(
    val matter: String,
    val sequence: Int,
    val at: Long,
    val payload: ByteArray,
    val previous: String,
    val digest: String,
)

/** 一条对外记录：什么时候、把什么、发给了谁。[content] 是密文。 */
@Entity(tableName = "outbound")
class OutboundRow(@PrimaryKey(autoGenerate = true) val id: Long = 0, val at: Long, val content: ByteArray)

/** 一次联网用掉的流量。 */
@Entity(tableName = "traffic")
data class TrafficRow(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val at: Long,
    val purpose: String,
    val sent: Long,
    val received: Long,
    val milliseconds: Long,
    val succeeded: Boolean,
)

/** 弹过的提醒，避免同一条弹两次。 */
@Entity(tableName = "reminded")
class RemindedRow(@PrimaryKey val key: String, val at: Long)

/** 其他要加密保存的小块内容，如设置、移交会话。 */
@Entity(tableName = "notes")
class NoteRow(@PrimaryKey val key: String, val content: ByteArray)

@Dao
interface RecordDao {
    @Query("SELECT * FROM records ORDER BY matter, sequence")
    fun watch(): Flow<List<RecordRow>>

    @Query("SELECT * FROM records WHERE matter = :matter ORDER BY sequence")
    suspend fun of(matter: String): List<RecordRow>

    /** 主键是事项加序号，同一个序号写两次会失败，不会悄悄覆盖。 */
    @Insert(onConflict = OnConflictStrategy.ABORT)
    suspend fun add(rows: List<RecordRow>)

    @Query("DELETE FROM records WHERE matter = :matter")
    suspend fun delete(matter: String)
}

@Dao
interface OutboundDao {
    @Query("SELECT * FROM outbound ORDER BY id DESC")
    fun watch(): Flow<List<OutboundRow>>

    @Insert
    suspend fun add(row: OutboundRow)

    @Query("SELECT * FROM traffic ORDER BY id DESC")
    fun watchTraffic(): Flow<List<TrafficRow>>

    @Insert
    suspend fun addTraffic(row: TrafficRow)
}

@Dao
interface NoteDao {
    @Query("SELECT * FROM notes WHERE `key` = :key")
    fun watch(key: String): Flow<NoteRow?>

    @Query("SELECT * FROM notes WHERE `key` = :key")
    suspend fun get(key: String): NoteRow?

    @Query("SELECT * FROM notes WHERE `key` LIKE :prefix || '%'")
    suspend fun startingWith(prefix: String): List<NoteRow>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun put(row: NoteRow)

    @Query("DELETE FROM notes WHERE `key` = :key")
    suspend fun delete(key: String)

    /** 返回 -1 表示已经弹过。 */
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun markReminded(row: RemindedRow): Long
}

@Database(
    entities = [RecordRow::class, OutboundRow::class, TrafficRow::class, RemindedRow::class, NoteRow::class],
    version = 1,
    exportSchema = true,
)
abstract class PocketDatabase : RoomDatabase() {
    abstract fun records(): RecordDao

    abstract fun outbound(): OutboundDao

    abstract fun notes(): NoteDao

    companion object {
        private const val NAME = "lexflow.db"

        fun open(context: Context): PocketDatabase = Room.databaseBuilder(context, PocketDatabase::class.java, NAME).build()

        /** 连文件一起删。只在钥匙丢了、里面的内容再也解不开时用。 */
        fun destroy(context: Context) = context.deleteDatabase(NAME)

        /** 只放在内存里，测试用。 */
        fun inMemory(context: Context): PocketDatabase = Room.inMemoryDatabaseBuilder(context, PocketDatabase::class.java).allowMainThreadQueries().build()
    }
}
