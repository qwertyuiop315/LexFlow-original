package com.lexflow.zuoshu

import android.content.Context
import com.lexflow.zuoshu.capture.Capturer
import com.lexflow.zuoshu.desk.Desk
import com.lexflow.zuoshu.entry.Notifier
import com.lexflow.zuoshu.entry.ReminderSchedule
import com.lexflow.zuoshu.entry.ShareChosen
import com.lexflow.zuoshu.matter.ConfirmationGate
import com.lexflow.zuoshu.platform.actions.ActionRunner
import com.lexflow.zuoshu.platform.net.CloudAssist
import com.lexflow.zuoshu.platform.net.HandoffDesk
import com.lexflow.zuoshu.platform.net.KnowledgeStore
import com.lexflow.zuoshu.platform.net.MeteredHttp
import com.lexflow.zuoshu.platform.reading.OnDeviceReader
import com.lexflow.zuoshu.platform.storage.DeviceKey
import com.lexflow.zuoshu.platform.storage.EvidenceFiles
import com.lexflow.zuoshu.platform.storage.MatterStore
import com.lexflow.zuoshu.platform.storage.NoteStore
import com.lexflow.zuoshu.platform.storage.OutboundLedger
import com.lexflow.zuoshu.platform.storage.SecretBox
import com.lexflow.zuoshu.platform.storage.SettingsStore
import com.lexflow.zuoshu.platform.storage.ZuoShuDatabase
import java.io.InputStream
import java.time.Clock
import javax.crypto.SecretKey
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.withContext

/** 全部对象在这里组装，需要什么一眼看得清。测试时换掉数据库、钥匙和时钟。 */
class Graph(
    val context: Context,
    val clock: Clock = Clock.systemDefaultZone(),
    private val database: ZuoShuDatabase = ZuoShuDatabase.open(context),
    key: SecretKey = DeviceKey.load(context),
) {
    private val box = SecretBox(key)
    private val asset: (String) -> InputStream = { context.assets.open(it) }

    val store = MatterStore(database.records(), box, clock::instant)
    val files = EvidenceFiles(context.filesDir.resolve("evidence"), context.cacheDir.resolve("shared"), box)
    val notes = NoteStore(database.notes(), box)
    val settings = SettingsStore(notes)
    val ledger = OutboundLedger(database.outbound(), box, clock::instant)
    val gate = ConfirmationGate(clock::instant)
    val actions = ActionRunner(context, gate, ledger, ShareChosen.sender(context))

    /** 最近一次分享时用户选的应用。 */
    val sharedTo = MutableStateFlow<String?>(null)

    private val http = MeteredHttp(ledger)
    val knowledge = KnowledgeStore(asset, context.filesDir.resolve("knowledge"), http)
    val handoff = HandoffDesk(http, notes, actions, clock::instant)
    val assist = CloudAssist(http, actions)

    val reader = OnDeviceReader(asset)
    val desk = Desk(store, knowledge, clock)
    val capturer = Capturer(context.contentResolver, reader, desk, files, settings, clock)

    val notifier = Notifier(context)
    val reminders = ReminderSchedule(context, desk, database.notes(), notifier, clock)

    /** 清空手机上的全部内容，已经弹出的通知和排好的提醒也一并撤掉。 */
    suspend fun eraseEverything() =
        withContext(Dispatchers.IO) {
            files.clear()
            database.clearAllTables()
            reader.release()
            notifier.cancelAll()
            reminders.plan()
        }
}
