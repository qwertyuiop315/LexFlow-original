package com.lexflow.pocket.ui.helper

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
import com.lexflow.pocket.handoff.DraftEdit
import com.lexflow.pocket.handoff.PackingChoice
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.privacy.AliasBook
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.draft.ConfirmSheet
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Choices
import com.lexflow.pocket.ui.parts.DeleteDialog
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.LinkRow
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.SwitchRow
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look

@Composable
fun HelperRoute(frame: Frame, page: Page.Helper) {
    val model = model("helper/${page.matter}/${page.code}") { HelperViewModel(frame.graph, page.matter) }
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
        TopBar("请人帮忙看看", frame::back)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 32.dp), Arrangement.spacedBy(18.dp)) {
            when (val current = state) {
                null -> Unit
                is HelperState.Scanning -> ScanView(onFound = model::scanned) { pick.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)) }
                is HelperState.ChooseMatter -> ChooseView(current.matters) { model.choose(current.pairing, it) }
                is HelperState.Packing -> PackingView(current) { packed = model.pack(current, it) }
                is HelperState.Waiting -> {
                    val owner = LocalLifecycleOwner.current
                    LaunchedEffect(current.ticket.confirmed) { if (current.ticket.confirmed) owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.poll() } }
                    WaitingView(current, frame.graph.desk.pack, onMatch = model::codesMatch, onAccept = model::accept, onLaw = { frame.go(Page.Article(it)) }) { model.close(frame::back) }
                }
            }
        }
    }
    val packing = state as? HelperState.Packing
    packed?.let { (action, aliases) ->
        ConfirmSheet(frame, action, onDismiss = { packed = null }) { approval ->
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
    Text("请帮手在电脑上打开 LexFlow 的「接手一件事」，扫一下屏幕上的二维码", style = Look.text.bodyLarge)
    if (allowed) {
        QrScanner(Modifier.fillMaxWidth().aspectRatio(1f).clip(Look.shapes.large), onFound)
    } else {
        PrimaryButton("打开相机扫码", Modifier.fillMaxWidth(), icon = R.drawable.ic_scan) { ask.launch(Manifest.permission.CAMERA) }
    }
    SecondaryButton("从相册选二维码", Modifier.fillMaxWidth(), icon = R.drawable.ic_image, onClick = onPicture)
    Hint("帮手可以是懂一点的同学、社区志愿者或者法律援助的老师。帮手看到的是换过代号的内容，不知道具体是谁。")
}

@Composable
private fun ChooseView(matters: List<Matter>, onChoose: (Matter) -> Unit) =
    Section("要请人看哪件事？") {
        if (matters.isEmpty()) Hint("还没有在办的事")
        matters.forEach { LinkRow(R.drawable.ic_laptop, "${it.counterpart} · ${it.title}", it.outstanding?.toString()) { onChoose(it) } }
    }

private val ASKS = listOf("稿子这样写行不行？", "材料还缺什么？", "下一步该怎么走？")

@Composable
fun PackingView(state: HelperState.Packing, onPack: (PackingChoice) -> Unit) {
    var ask by rememberSaveable { mutableStateOf(ASKS.first()) }
    var drafts by rememberSaveable { mutableStateOf(true) }
    var texts by rememberSaveable { mutableStateOf(false) }
    Section("想请帮手看什么？") { Choices(ASKS, ask, { it }) { ask = it } }
    Section("带上哪些内容") {
        Card {
            Hint("一定会带上：事情经过、证据拼图、还没确认的问题")
            if (state.assessment.matter.drafts.isNotEmpty()) SwitchRow("写好的稿子", "帮手可以直接在上面改", drafts) { drafts = it }
            SwitchRow("截图里认出的文字", "原图不会发出去", texts) { texts = it }
        }
    }
    PrimaryButton("先看看会发出什么", Modifier.fillMaxWidth()) { onPack(PackingChoice(texts, drafts, ask)) }
}

@Composable
fun WaitingView(state: HelperState.Waiting, pack: KnowledgePack, onMatch: () -> Unit, onAccept: (DraftEdit) -> Unit, onLaw: (String) -> Unit, onClose: () -> Unit) {
    if (!state.ticket.confirmed) {
        Card(color = Look.colors.pending.soft, padding = 20.dp) {
            Text("电脑上显示的是这四位数吗？", color = Look.colors.pending.text, style = Look.text.titleMedium)
            Text(state.ticket.checkCode.toList().joinToString(" "), color = Look.colors.pending.text, style = Look.text.displaySmall)
            Text("一样，说明内容只有那台电脑能打开。不一样就是有人在中间动了手脚，点「不一样」删掉。", color = Look.colors.pending.text, style = Look.text.bodyMedium)
            PrimaryButton("一样", Modifier.fillMaxWidth(), onClick = onMatch)
            PlainButton("不一样，删掉", color = Look.colors.urgent.text, onClick = onClose)
        }
        return
    }
    val advice = state.ticket.advice
    val ended = state.link == Link.ENDED
    if (ended || advice.isEmpty()) {
        Card {
            Text(if (ended) "这次移交已经结束了" else "已经交过去了，等帮手的意见", style = Look.text.titleMedium)
            Hint(if (ended) "帮手那边点了结束，或者过了三天。服务器上的内容已经删掉，收到过的意见还在手机上。" else "这个页面开着时会自动取回。可以先离开，回来再看。")
        }
    }
    if (state.link == Link.LOST) Hint("暂时连不上服务器，连上了会接着取。")
    advice.forEach { AdviceView(it, pack, onAccept, onLaw) }
    SecondaryButton(if (ended) "看完了，收起来" else "不用再看了，删掉中转的内容", Modifier.fillMaxWidth(), onClick = onClose)
}

@Composable
private fun AdviceView(advice: AdvicePacket, pack: KnowledgePack, onAccept: (DraftEdit) -> Unit, onLaw: (String) -> Unit) =
    Card {
        Text("帮手的意见", style = Look.text.titleLarge)
        if (advice.comment.isNotBlank()) Text(advice.comment, style = Look.text.bodyLarge)
        // 帮手引用的条文也要在法规库里查得到，查不到的不显示成依据。
        advice.laws.forEach { id -> pack.article(id)?.let { LinkRow(R.drawable.ic_book, pack.cite(id).orEmpty(), it.plain) { onLaw(id) } } }
        if (advice.evidenceRequests.isNotEmpty()) Hint("建议再补：${advice.evidenceRequests.joinToString("、")}")
        advice.draftEdits.forEach { edit ->
            Text("改过的稿子", style = Look.text.titleSmall)
            Text(edit.text, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
            if (edit.reason.isNotBlank()) Hint("为什么这么改：${edit.reason}")
            SecondaryButton("用这一版") { onAccept(edit) }
        }
    }
