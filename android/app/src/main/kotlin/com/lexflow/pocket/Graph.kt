package com.lexflow.pocket

import android.content.Context
import com.lexflow.pocket.check.Keeper
import com.lexflow.pocket.desk.Desk
import com.lexflow.pocket.entry.Notifier
import com.lexflow.pocket.entry.ReminderSchedule
import com.lexflow.pocket.entry.ShareChosen
import com.lexflow.pocket.matter.ConfirmationGate
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.platform.actions.ActionRunner
import com.lexflow.pocket.platform.inspect.Inspector
import com.lexflow.pocket.platform.inspect.Specimen
import com.lexflow.pocket.platform.net.CloudAssist
import com.lexflow.pocket.platform.net.HandoffDesk
import com.lexflow.pocket.platform.net.KnowledgeStore
import com.lexflow.pocket.platform.net.MeteredHttp
import com.lexflow.pocket.platform.reading.OnDeviceReader
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.platform.storage.KeySource
import com.lexflow.pocket.platform.storage.MatterStore
import com.lexflow.pocket.platform.storage.NoteStore
import com.lexflow.pocket.platform.storage.OutboundLedger
import com.lexflow.pocket.platform.storage.PocketDatabase
import com.lexflow.pocket.platform.storage.SecretBox
import com.lexflow.pocket.platform.storage.SettingsStore
import java.io.InputStream
import java.time.Clock
import java.util.concurrent.atomic.AtomicReference
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.withContext

/** 全部对象在这里组装，需要什么一眼看得清。测试时换掉数据库、钥匙和时钟。 */
class Graph(
    val context: Context,
    val clock: Clock = Clock.systemDefaultZone(),
    private val database: PocketDatabase = PocketDatabase.open(context),
    private val keys: KeySource,
) {
    private val box = SecretBox(keys.load())
    private val asset: (String) -> InputStream = { context.assets.open(it) }

    val store = MatterStore(database.records(), box, clock::instant)
    val files = EvidenceFiles(evidence(context), context.cacheDir.resolve("shared"), box)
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
    val inspector = Inspector(context, reader, clock)
    val keeper = Keeper(context.contentResolver, files)
    val desk = Desk(store, knowledge, clock)

    val notifier = Notifier(context)
    val reminders = ReminderSchedule(context, desk, database.notes(), notifier, clock)

    private val sample = AtomicReference<Result<Specimen>?>()

    /** 屏幕取样的画面和声音，等着结果页来取。只在内存里放着，取走就没了。没取成的话，取的时候说明原因。 */
    fun offerSample(taken: Result<Specimen>) = sample.set(taken)

    fun takeSample(): Specimen? = sample.getAndSet(null)?.getOrThrow()

    /** 删掉一件事：交给工作台的那份、记录、原图和提醒。别的事还在用的原图留着。 */
    suspend fun erase(matter: Matter) =
        withContext(Dispatchers.IO) {
            handoff.ticket(matter.id)?.let { handoff.withdraw(it) }
            store.delete(matter.id)
            sweep(matter.evidence)
            notifier.cancel(matter.id)
            reminders.plan()
        }

    /** 从一件事里拿掉一份材料，存下的原件和小图一起删。经过里留一条「删了一份材料」。 */
    suspend fun discard(matter: String, evidence: Evidence) =
        withContext(Dispatchers.IO) {
            desk.record(matter, MatterEvent.EvidenceRemoved(evidence.id))
            sweep(listOf(evidence))
        }

    /** 删掉这些材料的原件，别处还在用的留着。 */
    private suspend fun sweep(gone: List<Evidence>) {
        fun List<Evidence>.stored() = flatMap { listOfNotNull(it.file, it.preview) }.toSet()
        (gone.stored() - store.all().flatMap { it.evidence }.stored()).forEach(files::delete)
    }

    /** 清空手机上的全部内容，连钥匙也换掉。交出去还没结束的移交、已经弹出的通知和排好的提醒一并撤掉。 */
    suspend fun eraseEverything() =
        withContext(Dispatchers.IO) {
            handoff.tickets().map { async { handoff.withdraw(it) } }.awaitAll()
            files.clear()
            database.clearAllTables()
            box.rekey(keys.renew())
            reader.release()
            notifier.cancelAll()
            reminders.plan()
        }

    companion object {
        fun evidence(context: Context) = context.filesDir.resolve("evidence")
    }
}
