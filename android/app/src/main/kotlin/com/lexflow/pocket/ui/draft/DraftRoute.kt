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
import com.lexflow.pocket.desk.other
import com.lexflow.pocket.handoff.ServerAddress
import com.lexflow.pocket.knowledge.ActionOption
import com.lexflow.pocket.knowledge.DraftForm
import com.lexflow.pocket.knowledge.DraftTemplate
import com.lexflow.pocket.knowledge.FactField
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.knowledge.Position
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.matter.Approval
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Author
import com.lexflow.pocket.matter.Draft
import com.lexflow.pocket.matter.DraftChecker
import com.lexflow.pocket.matter.Drafting
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.Issue
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.privateWords
import com.lexflow.pocket.matter.taken
import com.lexflow.pocket.platform.actions.DocumentPdf
import com.lexflow.pocket.platform.net.ServerException
import com.lexflow.pocket.privacy.AliasBook
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.matter.COUNTERPART
import com.lexflow.pocket.ui.matter.FactDialog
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
    val assessment: Assessment,
    val option: ActionOption,
    val template: DraftTemplate,
    val draft: Draft,
    val issues: List<Issue>,
    val positions: List<Position>,
    val cloud: ServerAddress?,
    /** 稿子要用、还没填的事实。 */
    val missing: List<FactField> = emptyList(),
    val polishing: Boolean = false,
    /** 云端说明改了哪些地方。 */
    val notes: List<String> = emptyList(),
) {
    val playbook: Playbook get() = assessment.playbook
    val matter: Matter get() = assessment.matter
}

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
            val saved = assessment.matter.drafts.find { it.template == template.id && Drafting.outdatedFacts(it, assessment.matter, assessment.playbook).isEmpty() }
            val positions = Drafting(graph.desk.pack, assessment.playbook).suggestedPositions(assessment.matter)
            val draft = saved ?: write(assessment, template, Tone.GENTLE, positions)
            val cloud = settings.server.takeIf { settings.cloudAssist }?.let(ServerAddress::parse)?.takeIf { it.encrypted }
            current.value = checked(DraftView(assessment, option, template, draft, emptyList(), positions, cloud))
        }
    }

    fun edit(text: String) = change { it.copy(draft = it.draft.copy(text = text, editedByUser = true)) }

    fun compose(tone: Tone, positions: List<Position>) =
        change { it.copy(draft = write(it.assessment, it.template, tone, positions), positions = positions, notes = emptyList()) }

    /** 填了一项事实：记在这件事上，别的文书接着用，稿子跟着重写。 */
    fun fill(event: MatterEvent) {
        viewModelScope.launch {
            graph.desk.record(matter, event)
            val latest = graph.desk.assess(matter) ?: return@launch
            change { it.copy(assessment = latest, draft = write(latest, it.template, it.draft.tone, it.positions)) }
        }
    }

    private fun write(assessment: Assessment, template: DraftTemplate, tone: Tone, positions: List<Position>): Draft =
        Drafting(graph.desk.pack, assessment.playbook).compose(template, assessment.matter, tone, graph.desk.today, author, positions)

    private fun change(block: (DraftView) -> DraftView) {
        current.value = current.value?.let { checked(block(it)) }
    }

    /** 每改一次都重新核对金额、日期、法条和不该说的话。 */
    private fun checked(view: DraftView): DraftView {
        val drafting = Drafting(graph.desk.pack, view.playbook)
        val other = COUNTERPART.takeIf { drafting.missingCounterpart(view.template, view.matter) }
        return view.copy(
            issues = DraftChecker(graph.desk.pack).check(view.draft.text, view.matter, graph.desk.today),
            missing = listOfNotNull(other) + drafting.missingFacts(view.template, view.matter),
        )
    }

    fun masked(): Pair<ExternalAction.AskCloud, AliasBook>? {
        val view = current.value ?: return null
        val aliases = AliasBook()
        val text = aliases.mask(view.draft.text, view.matter.privateWords(view.playbook, author))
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
        val file = graph.files.expose("${view.draft.title}.pdf") { it.write(DocumentPdf.render(view.draft.title, view.draft.text)) }
        return ExternalAction.ShareFiles(listOf(file.path), view.draft.text, "用来打印、邮寄或发给${view.assessment.other}")
    }

    /** 用户说发出去了：把稿子和这一步都记下来。 */
    fun sent(via: String, then: () -> Unit) {
        val view = current.value ?: return
        viewModelScope.launch {
            graph.desk.record(matter, MatterEvent.DraftSaved(view.draft), view.option.taken(graph.desk.today, via, view.draft))
            graph.sharedTo.value = null
            then()
        }
    }

    fun keep(then: () -> Unit) {
        val view = current.value
        viewModelScope.launch {
            if (view != null && view.draft.editedByUser) graph.desk.record(matter, MatterEvent.DraftSaved(view.draft))
            then()
        }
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
    var filling by remember { mutableStateOf<FactField?>(null) }
    var opened by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(problem) {
        problem?.let {
            frame.messages.showSnackbar(it)
            model.problem.value = null
        }
    }
    val current = view ?: return
    val phone = current.option.channel?.let(frame.graph.desk.pack::channel)?.phone
    val receiver = current.assessment.other
    DraftScreen(
        current,
        DraftActions(
            back = { model.keep(frame::back) },
            edit = model::edit,
            compose = model::compose,
            fill = { filling = it },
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
        val issues = if (action is ExternalAction.Dial) emptyList() else current.issues
        GateSheet(frame, action, issues, onDismiss = { sending = null }) {
            sending = null
            opened = true
        }
    }
    asking?.let { (action, aliases) ->
        ConfirmSheet(frame.graph, action, onDismiss = { asking = null }) { approval ->
            asking = null
            model.polish(approval, aliases)
        }
    }
    filling?.let { fact ->
        FactDialog(fact, current.assessment, onDismiss = { filling = null }) { event ->
            filling = null
            model.fill(event)
        }
    }
    if (opened) {
        SentDialog(current.template.form, current.option.waitDays, sharedTo, onNo = { opened = false }) {
            opened = false
            model.sent(sharedTo ?: "自己发的") { frame.backTo(page.matter) }
        }
    }
}

/** 从分享面板回来后问一句。发没发只有用户知道，不替用户认定。 */
@Composable
private fun SentDialog(form: DraftForm, waitDays: Int, sharedTo: String?, onNo: () -> Unit, onYes: () -> Unit) =
    AlertDialog(
        onDismissRequest = onNo,
        containerColor = Look.colors.card,
        title = { Text(if (form == DraftForm.CALL_SCRIPT) "打完了吗？" else "发出去了吗？", style = Look.text.titleLarge) },
        text = {
            val later = if (waitDays > 0) "记下来之后，过 $waitDays 天没动静会提醒你。" else "记下来，以后翻得到。"
            Hint(listOfNotNull(sharedTo?.let { "看到你选了$it。" }, later).joinToString(""))
        },
        confirmButton = { PrimaryButton("记下来", onClick = onYes) },
        dismissButton = { PlainButton("还没有", onClick = onNo) },
    )
