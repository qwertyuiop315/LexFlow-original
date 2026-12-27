package com.lexflow.pocket.ui.draft

import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.handoff.ServerAddress
import com.lexflow.pocket.knowledge.ActionOption
import com.lexflow.pocket.knowledge.DraftForm
import com.lexflow.pocket.knowledge.DraftTemplate
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.knowledge.Position
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.matter.Approval
import com.lexflow.pocket.matter.Author
import com.lexflow.pocket.matter.Draft
import com.lexflow.pocket.matter.DraftChecker
import com.lexflow.pocket.matter.Drafting
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.Finding
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.PlaceFinder
import com.lexflow.pocket.matter.taken
import com.lexflow.pocket.platform.actions.DocumentPdf
import com.lexflow.pocket.platform.net.ServerException
import com.lexflow.pocket.privacy.AliasBook
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.theme.Look
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** 写稿页要显示的内容。[cloud] 为空表示没打开云端润色。 */
data class DraftView(
    val playbook: Playbook,
    val matter: Matter,
    val option: ActionOption,
    val template: DraftTemplate,
    val draft: Draft,
    val findings: List<Finding>,
    val positions: List<Position>,
    val cloud: ServerAddress?,
    /** 地点是从哪份材料里认出来的，要请用户核对。 */
    val placeFrom: String? = null,
    val polishing: Boolean = false,
    /** 云端说明改了哪些地方。 */
    val notes: List<String> = emptyList(),
)

class DraftViewModel(private val graph: Graph, private val matter: String, private val optionId: String) : ViewModel() {
    private var author = Author()
    private val current = MutableStateFlow<DraftView?>(null)
    val view: StateFlow<DraftView?> = current.asStateFlow()
    val problem = MutableStateFlow<String?>(null)

    init {
        viewModelScope.launch {
            val assessment = graph.desk.assess(matter) ?: return@launch
            val option = assessment.playbook.option(optionId) ?: return@launch
            val template = option.draft?.let(assessment.playbook::draft) ?: return@launch
            val settings = graph.settings.current()
            author = settings.author
            // 上次改到一半的稿子接着改；事实变了的旧稿不再用。
            val saved = assessment.matter.drafts.find { it.template == template.id && Drafting.outdatedFacts(it, assessment.matter).isEmpty() }
            // 合同这类材料里写着地点的，先替用户填上，请用户核对。
            val found = if (saved == null && assessment.matter.place == null && Drafting.needsPlace(template)) PlaceFinder.find(assessment.matter) else null
            val subject = if (found == null) assessment.matter else assessment.matter.copy(place = found.place)
            val positions = Drafting(graph.desk.pack, assessment.playbook).suggestedPositions(subject)
            val draft = saved ?: write(assessment.playbook, subject, template, Tone.GENTLE, positions)
            val cloud = settings.server.takeIf { settings.cloudAssist }?.let(ServerAddress::parse)
            current.value = checked(DraftView(assessment.playbook, subject, option, template, draft, emptyList(), positions, cloud, found?.from))
        }
    }

    fun edit(text: String) = change { it.copy(draft = it.draft.copy(text = text, editedByUser = true)) }

    fun compose(tone: Tone, positions: List<Position>) =
        change { it.copy(draft = write(it.playbook, it.matter, it.template, tone, positions), positions = positions, notes = emptyList()) }

    /** 改了地点，稿子跟着重写。 */
    fun place(text: String) =
        change { view ->
            val moved = view.matter.copy(place = text.ifBlank { null })
            view.copy(matter = moved, draft = write(view.playbook, moved, view.template, view.draft.tone, view.positions), placeFrom = null)
        }

    private fun write(playbook: Playbook, subject: Matter, template: DraftTemplate, tone: Tone, positions: List<Position>): Draft =
        Drafting(graph.desk.pack, playbook).compose(template, subject, tone, graph.desk.today, author, positions)

    private fun change(block: (DraftView) -> DraftView) {
        current.value = current.value?.let { checked(block(it)) }
    }

    /** 每改一次都重新核对金额、日期、法条和不该说的话。 */
    private fun checked(view: DraftView): DraftView = view.copy(findings = DraftChecker(graph.desk.pack).check(view.draft.text, view.matter, graph.desk.today))

    fun masked(): Pair<ExternalAction.AskCloud, AliasBook>? {
        val view = current.value ?: return null
        val aliases = AliasBook()
        val text = aliases.mask(view.draft.text, listOf(view.matter.counterpart))
        return ExternalAction.AskCloud(text, view.cloud?.url.orEmpty()) to aliases
    }

    fun polish(approval: Approval, aliases: AliasBook) {
        val view = current.value ?: return
        val server = view.cloud ?: return
        viewModelScope.launch {
            change { it.copy(polishing = true) }
            try {
                val polished = graph.assist.polish(approval, server, view.draft.tone.name.lowercase(), aliases)
                if (polished != null) change { it.copy(draft = it.draft.copy(text = polished.text, editedByUser = true), notes = polished.notes) }
            } catch (failed: ServerException) {
                problem.value = failed.message
            } finally {
                change { it.copy(polishing = false) }
            }
        }
    }

    /** 正式文书另外排成 PDF，方便打印和邮寄。 */
    fun pdf(): ExternalAction.ShareFiles? {
        val view = current.value ?: return null
        val file = graph.files.expose("${view.draft.title}.pdf", DocumentPdf.render(view.draft.title, view.draft.text))
        return ExternalAction.ShareFiles(listOf(file.path), view.draft.text, "用来打印、邮寄或发给${view.matter.counterpart}")
    }

    /** 用户说发出去了：把稿子和这一步都记下来。 */
    fun sent(via: String, then: () -> Unit) {
        val view = current.value ?: return
        viewModelScope.launch {
            record(placeOf(view), MatterEvent.DraftSaved(view.draft), view.option.taken(graph.desk.today, via, view.draft))
            graph.sharedTo.value = null
            then()
        }
    }

    fun keep(then: () -> Unit) {
        val view = current.value
        viewModelScope.launch {
            if (view != null) {
                val edited = view.draft.editedByUser
                // 只是从材料里认出来、用户没动过的地点，先不当成核对过。
                record(if (edited || view.placeFrom == null) placeOf(view) else null, if (edited) MatterEvent.DraftSaved(view.draft) else null)
            }
            then()
        }
    }

    /** 地点记在这件事上，别的文书接着用。 */
    private suspend fun placeOf(view: DraftView): MatterEvent? = view.matter.place?.takeIf { it != graph.store.get(matter)?.place }?.let(MatterEvent::PlaceNoted)

    private suspend fun record(vararg events: MatterEvent?) {
        val happened = events.filterNotNull()
        if (happened.isNotEmpty()) graph.desk.record(matter, *happened.toTypedArray())
    }
}

@Composable
fun DraftRoute(frame: Frame, page: Page.Draft) {
    val model = model("${page.matter}/${page.option}") { DraftViewModel(frame.graph, page.matter, page.option) }
    val view by model.view.collectAsStateWithLifecycle()
    val problem by model.problem.collectAsStateWithLifecycle()
    val sharedTo by frame.graph.sharedTo.collectAsStateWithLifecycle()
    var sending by remember { mutableStateOf<ExternalAction?>(null) }
    var asking by remember { mutableStateOf<Pair<ExternalAction.AskCloud, AliasBook>?>(null) }
    var opened by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(problem) {
        problem?.let {
            frame.messages.showSnackbar(it)
            model.problem.value = null
        }
    }
    val current = view ?: return
    val phone = current.option.channel?.let(frame.graph.desk.pack::channel)?.phone
    val receiver = current.matter.counterpart
    DraftScreen(
        current,
        DraftActions(
            back = { model.keep(frame::back) },
            edit = model::edit,
            compose = model::compose,
            place = model::place,
            polish = { asking = model.masked() },
            send = {
                sending =
                    if (current.template.form == DraftForm.CALL_SCRIPT && phone != null) {
                        ExternalAction.Dial(phone, current.option.title)
                    } else {
                        ExternalAction.SendText(current.draft.text, "发给$receiver")
                    }
            },
            pdf = { sending = model.pdf() },
            done = { opened = true },
        ),
        canDial = phone != null,
    )
    sending?.let { action ->
        val findings = if (action is ExternalAction.Dial) emptyList() else current.findings
        GateSheet(frame, action, findings, onDismiss = { sending = null }) {
            sending = null
            opened = true
        }
    }
    asking?.let { (action, aliases) ->
        ConfirmSheet(frame, action, onDismiss = { asking = null }) { approval ->
            asking = null
            model.polish(approval, aliases)
        }
    }
    if (opened) {
        SentDialog(current.option, sharedTo, onNo = { opened = false }) {
            opened = false
            model.sent(sharedTo ?: "自己发的") { frame.backTo(page.matter) }
        }
    }
}

/** 从分享面板回来后问一句。发没发只有用户知道，不替用户认定。 */
@Composable
private fun SentDialog(option: ActionOption, sharedTo: String?, onNo: () -> Unit, onYes: () -> Unit) =
    AlertDialog(
        onDismissRequest = onNo,
        containerColor = Look.colors.card,
        title = { Text(if (option.draft == "call-script") "打完了吗？" else "发出去了吗？", style = Look.text.titleLarge) },
        text = {
            val later = if (option.waitDays > 0) "记下来之后，过 ${option.waitDays} 天没动静会提醒你。" else "记下来，以后翻得到。"
            Hint(listOfNotNull(sharedTo?.let { "看到你选了$it。" }, later).joinToString(""))
        },
        confirmButton = { PrimaryButton("记下来", onClick = onYes) },
        dismissButton = { PlainButton("还没有", onClick = onNo) },
    )
