package com.lexflow.pocket.ui.workbench

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.lexflow.pocket.R
import com.lexflow.pocket.handoff.AdvicePacket
import com.lexflow.pocket.handoff.Attachment
import com.lexflow.pocket.handoff.DraftEdit
import com.lexflow.pocket.handoff.PackingChoice
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.Review
import com.lexflow.pocket.privacy.AliasBook
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.draft.ConfirmSheet
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Choices
import com.lexflow.pocket.ui.parts.DeleteDialog
import com.lexflow.pocket.ui.parts.EvidenceCardView
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.LinkRow
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.SwitchRow
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.parts.VerdictPanel
import com.lexflow.pocket.ui.parts.iconOf
import com.lexflow.pocket.ui.theme.Look
import com.lexflow.pocket.ui.trust.size
import kotlinx.coroutines.launch

@Composable
fun WorkbenchRoute(frame: Frame, page: Page.Workbench) {
    val model = model("workbench/${page.matter}/${page.code}") { WorkbenchViewModel(frame.graph, page.matter) }
    val state by model.state.collectAsStateWithLifecycle()
    val problem by model.problem.collectAsStateWithLifecycle()
    val stranded by model.stranded.collectAsStateWithLifecycle()
    var packed by remember { mutableStateOf<Pair<ExternalAction.HandOff, AliasBook>?>(null) }
    val pick = rememberLauncherForActivityResult(PickVisualMedia()) { uri -> uri?.let(model::scanned) }
    LaunchedEffect(Unit) { model.start(page.code) }
    LaunchedEffect(problem) {
        problem?.let {
            frame.messages.showSnackbar(it)
            model.problem.value = null
        }
    }
    Column(Modifier.fillMaxSize()) {
        TopBar("交给工作台", frame::back)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 32.dp), Arrangement.spacedBy(18.dp)) {
            when (val current = state) {
                null -> Unit
                is WorkbenchState.Scanning -> ScanView(onFound = model::scanned) { pick.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)) }
                is WorkbenchState.ChooseMatter -> ChooseView(current.matters) { model.choose(current.pairing, it) }
                is WorkbenchState.Packing -> PackingView(current) { packed = model.pack(current, it) }
                is WorkbenchState.Waiting -> {
                    val owner = LocalLifecycleOwner.current
                    LaunchedEffect(current.ticket.confirmed) { if (current.ticket.confirmed) owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.poll() } }
                    WaitingView(current, frame.graph.desk.pack, onMatch = model::codesMatch, onSend = model::sendRest, onAccept = model::accept, onLaw = { frame.go(Page.Article(it)) }) { model.close(frame::back) }
                }
            }
        }
    }
    val packing = state as? WorkbenchState.Packing
    packed?.let { (action, aliases) ->
        ConfirmSheet(frame.graph, action, onDismiss = { packed = null }) { approval ->
            packed = null
            packing?.let { model.deliver(approval, it, aliases) }
        }
    }
    if (stranded) {
        DeleteDialog(
            "没能删掉服务器上的那份",
            "连不上服务器，或者服务器没有处理成功。可以过一会儿再试，也可以先在手机上结束，服务器上的那份最晚三天后自动删除。",
            "先在手机上结束",
            onKeep = { model.stranded.value = false },
            onDelete = { model.leave(frame::back) },
        )
    }
}

@Composable
private fun ScanView(onFound: (String) -> Unit, onPicture: () -> Unit) {
    val context = LocalContext.current
    var allowed by remember { mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) }
    val ask = rememberLauncherForActivityResult(RequestPermission()) { allowed = it }
    Text("工作台能在电脑上用更多模型重看原文件，并由懂行的人给出意见", style = Look.text.bodyLarge)
    Hint("在电脑上打开 LexFlow 的「接手一件事」，扫一下屏幕上的二维码")
    if (allowed) {
        QrScanner(Modifier.fillMaxWidth().aspectRatio(1f).clip(Look.shapes.large), onFound)
    } else {
        PrimaryButton("打开相机扫码", Modifier.fillMaxWidth(), icon = R.drawable.ic_scan) { ask.launch(Manifest.permission.CAMERA) }
    }
    SecondaryButton("从相册选二维码", Modifier.fillMaxWidth(), icon = R.drawable.ic_image, onClick = onPicture)
    Hint("接手的可以是你信得过的律师、法律援助或者学校法律诊所的老师。对方看到的称呼和号码都换过代号。")
}

@Composable
private fun ChooseView(matters: List<Matter>, onChoose: (Matter) -> Unit) =
    Section("要交哪件事？") {
        if (matters.isEmpty()) Hint("还没有在办的事")
        matters.forEach { LinkRow(iconOf(it.finding?.evidence?.inspection?.media), it.title, it.finding?.verdict?.label) { onChoose(it) } }
    }

/** 服务器一次最多收这么多份。 */
private const val MOST_ORIGINALS = 5

private val ASKS = listOf("请复核是不是 AI 做的", "材料还缺什么？", "稿子这样写行不行？", "下一步该怎么走？")

@Composable
fun PackingView(state: WorkbenchState.Packing, onPack: (PackingChoice) -> Unit) {
    var ask by rememberSaveable { mutableStateOf(ASKS.first()) }
    var drafts by rememberSaveable { mutableStateOf(true) }
    var texts by rememberSaveable { mutableStateOf(false) }
    val originals = remember { mutableStateMapOf<String, Attachment>() }
    val matter = state.assessment.matter
    Section("想请对方看什么？") { Choices(ASKS, ask, { it }) { ask = it } }
    Section("带上哪些内容") {
        Card {
            Hint("一定会带上：手机初查的结果和文件指纹、事情经过（含对方回话的原文）、证据拼图、还没确认的问题")
            if (matter.drafts.isNotEmpty()) SwitchRow("写好的稿子", "对方可以直接在上面改", drafts) { drafts = it }
            SwitchRow("材料里的文字", "画面上的字、录音里的话，称呼和号码换成代号", texts) { texts = it }
        }
    }
    if (state.originals.isNotEmpty()) {
        Section("要不要连同原文件") {
            Hint("默认不带。带上原文件，工作台才能重新鉴别；它先在手机上加密再传；复核时要在工作台上解开，结束移交或过三天就删，对方转成案件的会留下。每份不超过 30 MB，最多带 $MOST_ORIGINALS 份")
            Card {
                state.originals.forEach { (id, attachment) ->
                    val title = matter.evidence.first { it.id == id }.title
                    SwitchRow(title, size(attachment.bytes), id in originals) { on ->
                        when {
                            !on -> originals -= id
                            originals.size < MOST_ORIGINALS -> originals[id] = attachment
                        }
                    }
                }
            }
        }
    }
    PrimaryButton("先看看会发出什么", Modifier.fillMaxWidth()) { onPack(PackingChoice(texts, drafts, originals.toMap(), ask)) }
}

@Composable
fun WaitingView(state: WorkbenchState.Waiting, pack: KnowledgePack, onMatch: () -> Unit, onSend: () -> Unit, onAccept: (DraftEdit) -> Unit, onLaw: (String) -> Unit, onClose: () -> Unit) {
    if (!state.ticket.confirmed) {
        Card(color = Look.colors.pending.soft, padding = 20.dp) {
            Text("电脑上显示的是这四位数吗？", color = Look.colors.pending.text, style = Look.text.titleMedium)
            Text(state.ticket.checkCode.toList().joinToString(" "), color = Look.colors.pending.text, style = Look.text.displaySmall)
            Text("一样，说明内容只有那台电脑能打开。不一样就是有人在中间动了手脚，点「不一样」删掉。${if (state.ticket.unsent.isEmpty()) "" else "原文件等你点了「一样」才传。"}", color = Look.colors.pending.text, style = Look.text.bodyMedium)
            PrimaryButton("一样", Modifier.fillMaxWidth(), onClick = onMatch)
            PlainButton("不一样，删掉", color = Look.colors.urgent.text, onClick = onClose)
        }
        return
    }
    val advice = state.ticket.advice
    val ended = state.link == Link.ENDED
    if (ended || advice.isEmpty()) {
        Card {
            Text(if (ended) "这次移交已经结束了" else "已经交过去了，等对方的意见", style = Look.text.titleMedium)
            Hint(if (ended) "对方点了结束，或者过了三天。服务器上的内容已经删掉，收到过的意见还在手机上。" else "这个页面开着时会自动取回。可以先离开，回来再看。")
        }
    }
    if (state.link == Link.LOST) Hint("暂时连不上服务器，连上了会接着取。")
    val unsent = state.ticket.unsent.size
    if (unsent > 0 && !ended) {
        Card {
            Text(if (state.sending) "正在传原文件，还剩 $unsent 份" else "还有 $unsent 份原文件没传到", style = Look.text.titleMedium)
            Hint(if (state.sending) "加密以后才离开手机。传完之前先别关这个页面。" else "说明已经到了。网络好了可以接着传，传过的不用重来。")
            if (!state.sending) SecondaryButton("接着传", Modifier.fillMaxWidth(), onClick = onSend)
        }
    }
    advice.forEach { AdviceView(it, state.matter, pack, onAccept, onLaw) }
    SecondaryButton(if (ended) "看完了，收起来" else "不用再看了，删掉中转的内容", Modifier.fillMaxWidth(), onClick = onClose)
}

@Composable
private fun AdviceView(advice: AdvicePacket, matter: Matter?, pack: KnowledgePack, onAccept: (DraftEdit) -> Unit, onLaw: (String) -> Unit) =
    Card {
        Text("工作台的意见", style = Look.text.titleLarge)
        advice.reviews.forEach { ReviewView(it, matter) }
        if (advice.comment.isNotBlank()) Text(advice.comment, style = Look.text.bodyLarge)
        // 对方引用的条文也要在法规库里查得到，查不到的不显示成依据。
        advice.laws.forEach { id -> pack.article(id)?.let { LinkRow(R.drawable.ic_book, pack.cite(id).orEmpty(), it.plain) { onLaw(id) } } }
        if (advice.evidenceRequests.isNotEmpty()) Hint("建议再补：${advice.evidenceRequests.joinToString("、")}")
        advice.draftEdits.forEach { edit ->
            Text("改过的稿子", style = Look.text.titleSmall)
            Text(edit.text, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
            if (edit.reason.isNotBlank()) Hint("为什么这么改：${edit.reason}")
            // 换好了就写在原处，不弹提示条：提示条会盖住页面最下面的按钮。
            val used = matter?.drafts?.any { it.id == edit.id && it.text == edit.text } == true
            if (used) Hint("已经换成这一版", color = Look.colors.confirmed.text) else SecondaryButton("用这一版") { onAccept(edit) }
        }
    }

/** 工作台重看原文件的结果，和手机初查的摆在一起。结论不一样时尤其要看清楚。 */
@Composable
private fun ReviewView(review: Review, matter: Matter?) {
    val evidence = matter?.evidence?.find { it.id == review.material }
    val before = evidence?.inspection?.verdict
    Hint(listOfNotNull(evidence?.title, before?.let { "手机初查：${it.label}" }).joinToString(" · "))
    VerdictPanel(review.verdict, from = "工作台复核")
    review.cards.forEach { EvidenceCardView(it) }
    review.note?.takeIf(String::isNotBlank)?.let { Text(it, style = Look.text.bodyMedium) }
}
