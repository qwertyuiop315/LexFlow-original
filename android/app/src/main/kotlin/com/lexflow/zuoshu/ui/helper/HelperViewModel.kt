package com.lexflow.zuoshu.ui.helper

import android.net.Uri
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.lexflow.zuoshu.Graph
import com.lexflow.zuoshu.desk.toTheEnd
import com.lexflow.zuoshu.handoff.AdvicePacket
import com.lexflow.zuoshu.handoff.CasePacker
import com.lexflow.zuoshu.handoff.DraftEdit
import com.lexflow.zuoshu.handoff.PackingChoice
import com.lexflow.zuoshu.handoff.Packets
import com.lexflow.zuoshu.handoff.Pairing
import com.lexflow.zuoshu.handoff.TamperedException
import com.lexflow.zuoshu.matter.Approval
import com.lexflow.zuoshu.matter.Assessment
import com.lexflow.zuoshu.matter.ExternalAction
import com.lexflow.zuoshu.matter.Matter
import com.lexflow.zuoshu.matter.MatterEvent
import com.lexflow.zuoshu.platform.net.HandoffTicket
import com.lexflow.zuoshu.platform.net.ServerException
import com.lexflow.zuoshu.platform.reading.Images
import com.lexflow.zuoshu.privacy.AliasBook
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** 请人帮忙走到哪一步了。 */
sealed interface HelperState {
    /** 扫电脑上的二维码。 */
    data object Scanning : HelperState

    /** 从系统相机扫码进来，还不知道要交哪件事。 */
    data class ChooseMatter(val pairing: Pairing, val matters: List<Matter>) : HelperState

    data class Packing(val pairing: Pairing, val assessment: Assessment) : HelperState

    /** 已经交出去了，等意见。[confirmed] 为假时先请用户比对核对码。 */
    data class Waiting(val ticket: HandoffTicket, val confirmed: Boolean, val advice: List<AdvicePacket>) : HelperState
}

class HelperViewModel(private val graph: Graph, private var matter: String?) : ViewModel() {
    private val current = MutableStateFlow<HelperState?>(null)
    val state: StateFlow<HelperState?> = current.asStateFlow()
    val problem = MutableStateFlow<String?>(null)

    fun start(code: String?) {
        if (current.value != null) return
        viewModelScope.launch {
            val ticket = matter?.let { graph.handoff.ticket(it) }
            current.value = if (ticket != null) HelperState.Waiting(ticket, confirmed = true, advice = emptyList()) else HelperState.Scanning
            code?.let(::scanned)
        }
    }

    fun scanned(text: String) {
        if (current.value !is HelperState.Scanning) return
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
        val assessment = matter?.let { graph.desk.assess(it) }
        current.value = if (assessment != null) HelperState.Packing(pairing, assessment) else HelperState.ChooseMatter(pairing, graph.desk.matters().filter { it.outcome == null })
    }

    fun choose(pairing: Pairing, chosen: Matter) {
        matter = chosen.id
        viewModelScope.launch { next(pairing) }
    }

    /** 整理出要交的内容。代号对照表留在手机上。 */
    fun pack(state: HelperState.Packing, choice: PackingChoice): Pair<ExternalAction.HandOff, AliasBook> {
        val aliases = AliasBook()
        val matter = state.assessment.matter
        val names = listOf(matter.counterpart) + listOfNotNull(matter.counterpart.takeIf { it.length > 2 }?.takeLast(2))
        val packet = CasePacker(aliases, names).pack(state.assessment, choice)
        return ExternalAction.HandOff(packet.readable(), Packets.encode(packet).decodeToString(), "电脑上的帮手（${state.pairing.server.url}）") to aliases
    }

    fun deliver(approval: Approval, state: HelperState.Packing, aliases: AliasBook) {
        viewModelScope.launch {
            try {
                val matter = state.assessment.matter.id
                val ticket =
                    toTheEnd {
                        graph.handoff.deliver(approval, state.pairing, matter, aliases)?.also {
                            graph.desk.record(matter, MatterEvent.HandedOff("电脑上的帮手", approval.digest))
                        }
                    }
                if (ticket == null) {
                    problem.value = "确认过期了，请再点一次"
                } else {
                    current.value = HelperState.Waiting(ticket, confirmed = false, advice = emptyList())
                }
            } catch (failed: ServerException) {
                problem.value = failed.message
            }
        }
    }

    fun codesMatch() {
        (current.value as? HelperState.Waiting)?.let { current.value = it.copy(confirmed = true) }
    }

    /** 页面开着时每隔几秒取一次，不在后台一直连着。 */
    suspend fun poll() {
        while (viewModelScope.isActive) {
            val waiting = current.value as? HelperState.Waiting
            if (waiting != null && waiting.confirmed && !collect(waiting)) return
            delay(POLL_MILLIS)
        }
    }

    private suspend fun collect(waiting: HelperState.Waiting): Boolean =
        try {
            val advice =
                toTheEnd {
                    graph.handoff.collect(waiting.ticket).also { received ->
                        val events = received.filter { it.comment.isNotBlank() }.map { MatterEvent.AdviceReceived("帮手", it.comment, it.laws) }
                        if (events.isNotEmpty()) graph.desk.record(waiting.ticket.matter, *events.toTypedArray())
                    }
                }
            if (advice.isNotEmpty()) {
                val ticket = graph.handoff.ticket(waiting.ticket.matter) ?: waiting.ticket
                current.value = waiting.copy(ticket = ticket, advice = waiting.advice + advice)
            }
            true
        } catch (failed: ServerException) {
            problem.value = failed.message
            false
        } catch (_: TamperedException) {
            problem.value = "收到的意见校验不通过，没有打开"
            false
        }

    /** 采用帮手改过的稿子。原稿的记录还在，只是换成新的内容。 */
    fun accept(edit: DraftEdit) {
        val waiting = current.value as? HelperState.Waiting ?: return
        viewModelScope.launch {
            val draft = graph.store.get(waiting.ticket.matter)?.drafts?.find { it.id == edit.id } ?: return@launch
            graph.desk.record(waiting.ticket.matter, MatterEvent.DraftSaved(draft.copy(text = edit.text, editedByUser = true)))
            problem.value = "《${draft.title}》已经换成改过的"
        }
    }

    /** 不用帮手了：中转服务器上的密文和本机的钥匙一起删。 */
    fun close(then: () -> Unit) {
        val waiting = current.value as? HelperState.Waiting ?: return
        viewModelScope.launch {
            try {
                toTheEnd { graph.handoff.close(waiting.ticket) }
                then()
            } catch (failed: ServerException) {
                problem.value = failed.message
            }
        }
    }

    private companion object {
        const val POLL_MILLIS = 5_000L
    }
}
