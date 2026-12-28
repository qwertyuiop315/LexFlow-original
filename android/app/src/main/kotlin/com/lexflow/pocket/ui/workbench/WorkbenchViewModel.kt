package com.lexflow.pocket.ui.workbench

import android.net.Uri
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.desk.toTheEnd
import com.lexflow.pocket.handoff.Attachment
import com.lexflow.pocket.handoff.CasePacker
import com.lexflow.pocket.handoff.DraftEdit
import com.lexflow.pocket.handoff.Packets
import com.lexflow.pocket.handoff.PackingChoice
import com.lexflow.pocket.handoff.Pairing
import com.lexflow.pocket.handoff.TamperedException
import com.lexflow.pocket.inspect.file.FileFormat
import com.lexflow.pocket.matter.Approval
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Review
import com.lexflow.pocket.matter.privateWords
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.platform.net.HandoffTicket
import com.lexflow.pocket.platform.net.ServerException
import com.lexflow.pocket.platform.reading.Images
import com.lexflow.pocket.privacy.AliasBook
import com.lexflow.pocket.privacy.SensitiveKind
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** 请人帮忙走到哪一步了。 */
sealed interface WorkbenchState {
    /** 扫电脑上的二维码。 */
    data object Scanning : WorkbenchState

    /** 从系统相机扫码进来，还不知道要交哪件事。 */
    data class ChooseMatter(val pairing: Pairing, val matters: List<Matter>) : WorkbenchState

    /** [known] 是光看写法认不出来、要换成代号的内容。 */
    data class Packing(val pairing: Pairing, val assessment: Assessment, val originals: Map<String, Attachment>, val known: Map<String, SensitiveKind>) : WorkbenchState

    /** 已经交出去了，等意见。 */
    data class Waiting(val ticket: HandoffTicket, val matter: Matter?, val link: Link = Link.OPEN, val sending: Boolean = false) : WorkbenchState
}

/** 和中转服务器的联系。 */
enum class Link {
    OPEN,

    /** 暂时连不上，连上了接着取。 */
    LOST,

    /** 对方先结束了，或者过了期限，服务器上已经没有这次移交。 */
    ENDED,
}

class WorkbenchViewModel(private val graph: Graph, private var matter: String?) : ViewModel() {
    private val current = MutableStateFlow<WorkbenchState?>(null)
    val state: StateFlow<WorkbenchState?> = current.asStateFlow()
    val problem = MutableStateFlow<String?>(null)

    /** 取意见和传文件都会改页面，一次只做一样，免得后写的把先写的盖掉。 */
    private val turn = Mutex()

    /** 想结束却连不上服务器，要不要先在手机上结束，由用户定。 */
    val stranded = MutableStateFlow(false)

    fun start(code: String?) {
        if (current.value != null) return
        viewModelScope.launch {
            val ticket = matter?.let { graph.handoff.ticket(it) }
            current.value = if (ticket != null) waiting(ticket) else WorkbenchState.Scanning
            if (ticket != null && code != null) problem.value = UNFINISHED
            code?.let(::scanned)
        }
    }

    fun scanned(text: String) {
        if (current.value !is WorkbenchState.Scanning) return
        Pairing.parse(text, graph.clock.instant())
            .onSuccess { pairing -> viewModelScope.launch { next(pairing) } }
            .onFailure { problem.value = it.message }
    }

    fun scanned(picture: Uri) {
        viewModelScope.launch {
            try {
                val text = withContext(Dispatchers.IO) { QrCodes.read(Images.load(graph.context.contentResolver, picture).image) }
                if (text == null) problem.value = "这张图里没有二维码" else scanned(text)
            } catch (unreadable: IOException) {
                problem.value = unreadable.message
            }
        }
    }

    private suspend fun next(pairing: Pairing) {
        if (matter?.let { resumed(it) } == true) return
        val assessment = matter?.let { graph.desk.assess(it) }
        current.value =
            if (assessment != null) {
                val known = assessment.matter.privateWords(assessment.playbook, graph.settings.current().author)
                WorkbenchState.Packing(pairing, assessment, originals(assessment.matter), known)
            } else {
                WorkbenchState.ChooseMatter(pairing, graph.desk.matters().filter { it.outcome == null })
            }
    }

    /** 上次交出去的还没结束，就回到那一次。再交一遍会盖掉它的钥匙，那边的意见就解不开了。 */
    private suspend fun resumed(matter: String): Boolean {
        val ticket = graph.handoff.ticket(matter) ?: return false
        problem.value = UNFINISHED
        current.value = waiting(ticket)
        return true
    }

    fun choose(pairing: Pairing, chosen: Matter) {
        matter = chosen.id
        viewModelScope.launch { next(pairing) }
    }

    /** 整理出要交的内容。代号对照表留在手机上。 */
    fun pack(state: WorkbenchState.Packing, choice: PackingChoice): Pair<ExternalAction.HandOff, AliasBook> {
        val aliases = AliasBook()
        val packet = CasePacker(aliases, state.known).pack(state.assessment, choice)
        return ExternalAction.HandOff(packet.readable(), Packets.encode(packet).decodeToString(), "工作台（${state.pairing.server.url}）", choice.attachments.keys.toList()) to aliases
    }

    fun deliver(approval: Approval, state: WorkbenchState.Packing, aliases: AliasBook) {
        viewModelScope.launch {
            try {
                val matter = state.assessment.matter.id
                if (resumed(matter)) return@launch
                val ticket =
                    toTheEnd {
                        graph.handoff.deliver(approval, state.pairing, matter, aliases)?.also {
                            graph.desk.record(matter, MatterEvent.HandedOff("工作台", approval.digest))
                        }
                    }
                if (ticket == null) {
                    problem.value = "确认过期了，请再点一次"
                } else {
                    current.value = waiting(ticket)
                }
            } catch (failed: ServerException) {
                problem.value = failed.message
            }
        }
    }

    /** 两边的四位数一样，原文件这时才开始传。 */
    fun codesMatch() {
        viewModelScope.launch {
            turn.withLock {
                val waiting = current.value as? WorkbenchState.Waiting ?: return@withLock
                current.value =
                    try {
                        waiting.copy(ticket = graph.handoff.matched(waiting.ticket))
                    } catch (_: ServerException) {
                        waiting.copy(link = Link.ENDED)
                    }
            }
            send()
        }
    }

    /** 上次没传完，接着传。 */
    fun sendRest() {
        viewModelScope.launch { send() }
    }

    private suspend fun send() =
        turn.withLock {
            val waiting = current.value as? WorkbenchState.Waiting ?: return@withLock
            val matter = waiting.matter
            if (waiting.ticket.unsent.isEmpty() || matter == null) return@withLock
            change { it.copy(sending = true) }
            try {
                val sent = toTheEnd { graph.handoff.sendFiles(waiting.ticket) { original(matter, it) } }
                change { it.copy(ticket = sent, link = Link.OPEN, sending = false) }
            } catch (failed: ServerException) {
                problem.value = "原文件没传完：${failed.message}"
                val left = graph.handoff.ticket(matter.id) ?: waiting.ticket
                change { it.copy(ticket = left, sending = false) }
            }
        }

    /** 每隔几秒取一次，直到这次移交结束。页面不在眼前时由界面停掉，不在后台一直连着。 */
    suspend fun poll() {
        while (turn.withLock { fetch() }) delay(POLL_MILLIS)
    }

    /** 取一次，返回还要不要接着取。 */
    private suspend fun fetch(): Boolean {
        val waiting = current.value as? WorkbenchState.Waiting ?: return false
        return try {
            current.value = waiting(collect(waiting.ticket))
            true
        } catch (failed: ServerException) {
            change { it.copy(link = if (failed.gone) Link.ENDED else Link.LOST) }
            !failed.gone
        } catch (_: TamperedException) {
            problem.value = "收到的意见校验不通过，没有打开"
            false
        }
    }

    /** 新到的意见记进这件事的经过。 */
    private suspend fun collect(ticket: HandoffTicket): HandoffTicket =
        toTheEnd {
            graph.handoff.collect(ticket).run {
                val events = fresh.map { MatterEvent.AdviceReceived("工作台", it.comment, it.laws, accepted(ticket.matter, it.reviews)) }
                if (events.isNotEmpty()) graph.desk.record(ticket.matter, *events.toTypedArray())
                this.ticket
            }
        }

    /** 复核的必须是手机上这一份：编号和指纹都对得上才收，免得张冠李戴。 */
    private suspend fun accepted(matter: String, reviews: List<Review>): List<Review> {
        val mine = graph.store.get(matter)?.evidence.orEmpty().associate { it.id to it.sha256 }
        return reviews.filter { mine[it.material] == it.sha256 }
    }

    /** 只改自己管的那几样。传文件要好一会儿，这中间别处改过的不能盖回去。 */
    private fun change(step: (WorkbenchState.Waiting) -> WorkbenchState.Waiting) = current.update { if (it is WorkbenchState.Waiting) step(it) else it }

    private suspend fun waiting(ticket: HandoffTicket) = WorkbenchState.Waiting(ticket, graph.store.get(ticket.matter))

    /** 手机里存着原文件的图片、视频和录音，和它们的大小。自己写的文字不在内：里面有真名，要换成代号才能交。 */
    private suspend fun originals(matter: Matter): Map<String, Attachment> =
        withContext(Dispatchers.IO) {
            val found =
                matter.evidence.mapNotNull { item ->
                    val file = item.file ?: return@mapNotNull null
                    typeOf(file, item.inspection?.media)?.let { item.id to Attachment(it, graph.files.size(file)) }
                }
            found.filter { (_, original) -> original.bytes <= LARGEST }.toMap()
        }

    /** 看文件开头认格式，工作台靠它决定怎么播放。 */
    private fun typeOf(file: String, media: Media?): String? =
        FileFormat.of(graph.files.head(file, FileFormat.HEAD))?.mime
            ?: when (media) {
                Media.IMAGE -> "image/*"
                Media.VIDEO -> "video/*"
                Media.AUDIO -> "audio/*"
                Media.TEXT, null -> null
            }

    private suspend fun original(matter: Matter, evidence: String): ByteArray =
        withContext(Dispatchers.IO) { graph.files.read(checkNotNull(matter.evidence.first { it.id == evidence }.file)) }

    /** 采用工作台改过的稿子。原稿的记录还在，只是换成新的内容。 */
    fun accept(edit: DraftEdit) {
        val waiting = current.value as? WorkbenchState.Waiting ?: return
        viewModelScope.launch {
            val draft = graph.store.get(waiting.ticket.matter)?.drafts?.find { it.id == edit.id } ?: return@launch
            graph.desk.record(waiting.ticket.matter, MatterEvent.DraftSaved(draft.copy(text = edit.text, editedByUser = true)))
            val matter = graph.store.get(waiting.ticket.matter)
            change { it.copy(matter = matter) }
        }
    }

    /** 不用再看了：中转服务器上的密文和本机的钥匙一起删。 */
    fun close(then: () -> Unit) {
        val waiting = current.value as? WorkbenchState.Waiting ?: return
        viewModelScope.launch {
            try {
                toTheEnd { graph.handoff.close(waiting.ticket) }
                then()
            } catch (_: ServerException) {
                stranded.value = true
            }
        }
    }

    /** 连不上服务器，先在手机上结束。 */
    fun leave(then: () -> Unit) {
        val waiting = current.value as? WorkbenchState.Waiting ?: return
        viewModelScope.launch {
            toTheEnd { graph.handoff.withdraw(waiting.ticket) }
            then()
        }
    }

    private companion object {
        const val UNFINISHED = "这件事上次交出去的还没结束。要换一台电脑，先在这里结束这一次"
        const val POLL_MILLIS = 5_000L

        /** 和服务器收的上限一样。 */
        const val LARGEST = 30L * 1024 * 1024
    }
}
