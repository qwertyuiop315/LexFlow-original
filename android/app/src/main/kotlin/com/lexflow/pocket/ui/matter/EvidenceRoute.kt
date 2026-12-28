package com.lexflow.pocket.ui.matter

import android.widget.MediaController
import android.widget.VideoView
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.R
import com.lexflow.pocket.desk.toTheEnd
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.Finding
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.platform.actions.ResultCard
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.draft.GateSheet
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.DeleteDialog
import com.lexflow.pocket.ui.parts.EvidenceCardView
import com.lexflow.pocket.ui.parts.Glyph
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.parts.VerdictPanel
import com.lexflow.pocket.ui.parts.pictureOf
import com.lexflow.pocket.ui.theme.Look
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

/** 解密出来核对过的一份材料。[intact] 为假说明存档的文件被动过；[preview] 是它的小图。 */
class OpenedFile(val intact: Boolean, val preview: ByteArray?)

class EvidenceViewModel(private val graph: Graph, private val matter: String, private val evidence: String) : ViewModel() {
    val assessment: StateFlow<Assessment?> = graph.desk.watch(matter).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val opened = MutableStateFlow<OpenedFile?>(null)

    /** 为了播放临时解出来的文件，离开页面就删。 */
    val playing = MutableStateFlow<File?>(null)

    init {
        viewModelScope.launch(Dispatchers.IO) {
            val item = graph.store.get(matter)?.evidence?.find { it.id == evidence } ?: return@launch
            val intact = item.file?.let(graph.files::intact) ?: true
            // 图片直接看原图，视频看小图。
            val shown = if (item.inspection?.media == Media.IMAGE) item.file ?: item.preview else item.preview
            opened.value = OpenedFile(intact, shown?.takeIf(graph.files::intact)?.let(graph.files::read))
        }
    }

    fun adopt(finding: Finding, adopted: Set<String>) {
        viewModelScope.launch { graph.desk.record(matter, MatterEvent.CardsAdopted(finding.evidence.id, adopted)) }
    }

    /** [toTheEnd]：删到一半离开页面，也要删完。 */
    fun discard(item: Evidence, then: () -> Unit) {
        viewModelScope.launch {
            toTheEnd { graph.discard(matter, item) }
            then()
        }
    }

    fun play(item: Evidence) {
        val file = item.file ?: return
        viewModelScope.launch(Dispatchers.IO) { playing.value = graph.files.expose(if (item.inspection?.media == Media.VIDEO) "播放.mp4" else "播放.m4a") { graph.files.copyTo(file, it) } }
    }

    fun card(finding: Finding): ExternalAction? {
        val item = finding.evidence
        val inspection = item.inspection?.copy(verdict = finding.verdict, cards = finding.cards) ?: return null
        return ResultCard.share(graph.files, inspection, item.sha256.orEmpty(), item.preview?.takeIf(graph.files::intact)?.let(graph.files::read), finding.review != null)
    }

    override fun onCleared() {
        playing.value?.delete()
    }
}

@Composable
fun EvidenceRoute(frame: Frame, page: Page.Evidence) {
    val model = model("${page.matter}/${page.evidence}") { EvidenceViewModel(frame.graph, page.matter, page.evidence) }
    val assessment by model.assessment.collectAsStateWithLifecycle()
    val opened by model.opened.collectAsStateWithLifecycle()
    val playing by model.playing.collectAsStateWithLifecycle()
    var sharing by remember { mutableStateOf<ExternalAction?>(null) }
    var discarding by remember { mutableStateOf(false) }
    val matter = assessment?.matter ?: return
    val evidence = matter.evidence.find { it.id == page.evidence } ?: return
    val finding = matter.findings.find { it.evidence.id == page.evidence }
    EvidenceScreen(
        evidence,
        finding,
        opened,
        adopted = finding?.takeIf { matter.phase == Phase.WORKING }?.let { found -> matter.adoptedCards(found).map { it.id }.toSet() },
        playing,
        EvidenceActions(
            back = frame::back,
            adopt = { cards -> finding?.let { model.adopt(it, cards) } },
            play = { model.play(evidence) },
            share = { sharing = finding?.let(model::card) },
            discard = { discarding = true },
        ),
    )
    if (discarding) {
        DeleteDialog(
            "删掉「${evidence.title}」？",
            "存下的原件会从手机上删掉，找不回来。认出来的文字还留在这件事的加密记录里，删掉整件事才会一起清掉。",
            "删掉",
            onKeep = { discarding = false },
            onDelete = { model.discard(evidence, frame::back) },
        )
    }
    sharing?.let { action -> GateSheet(frame, action, onDismiss = { sharing = null }) { sharing = null } }
}

class EvidenceActions(val back: () -> Unit, val adopt: (Set<String>) -> Unit, val play: () -> Unit, val share: () -> Unit, val discard: () -> Unit)

/** 一份材料：原件还在不在、有没有动过，鉴别出了什么，哪些依据可以写进文书。[adopted] 为空表示还没有要办的事。 */
@Composable
fun EvidenceScreen(evidence: Evidence, finding: Finding?, opened: OpenedFile?, adopted: Set<String>?, playing: File?, actions: EvidenceActions) =
    Column(Modifier.fillMaxSize()) {
        TopBar(evidence.title, actions.back)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 40.dp), Arrangement.spacedBy(18.dp)) {
            Preview(evidence, opened, playing, actions.play)
            opened?.let { Integrity(evidence, it.intact) }
            finding?.let { Findings(it, adopted, actions) }
            evidence.text?.takeIf { it.isNotBlank() }?.let { text ->
                Section(contents(evidence.inspection?.media)) { SelectionContainer { Text(text, color = Look.colors.inkSoft, style = Look.text.bodyMedium) } }
            }
            Hint(listOfNotNull(evidence.origin, evidence.happenedAt?.toLocalDate()?.let(::readable)).joinToString(" · "))
            Hint("真要打官司，请保留原来的手机、聊天记录和原文件，不要删，也不要重新导出。")
            PlainButton("删掉这份材料", color = Look.colors.urgent.text, onClick = actions.discard)
        }
    }

private fun contents(media: Media?): String =
    when (media) {
        Media.TEXT -> "全文"
        Media.AUDIO -> "听出来的话，以录音为准"
        Media.VIDEO -> "画面上的字和听出来的话"
        Media.IMAGE, null -> "画面上的字"
    }

@Composable
private fun Preview(evidence: Evidence, opened: OpenedFile?, playing: File?, onPlay: () -> Unit) {
    val media = evidence.inspection?.media
    val picture = remember(opened) { opened?.preview?.let(::pictureOf) }
    when {
        playing != null ->
            AndroidView(
                { context ->
                    VideoView(context).apply {
                        setMediaController(MediaController(context).also { it.setAnchorView(this) })
                        setVideoPath(playing.path)
                        start()
                    }
                },
                Modifier.fillMaxWidth().aspectRatio(if (media == Media.VIDEO && picture != null) picture.width.toFloat() / picture.height else 3f).clip(Look.shapes.medium),
            )
        picture != null -> Image(picture, evidence.title, Modifier.fillMaxWidth().clip(Look.shapes.medium), contentScale = ContentScale.FillWidth)
    }
    // 屏幕取样只存了其中一帧的图，没有可以播放的文件。
    if (playing == null && evidence.file != null && evidence.arrival != Arrival.SCREEN && (media == Media.VIDEO || media == Media.AUDIO)) {
        SecondaryButton(if (media == Media.VIDEO) "播放原视频" else "播放录音", icon = if (media == Media.VIDEO) R.drawable.ic_video else R.drawable.ic_sound, onClick = onPlay)
    }
}

/** 核对它和存进来时是不是同一份。 */
@Composable
private fun Integrity(evidence: Evidence, intact: Boolean) {
    val tone = if (intact) Look.colors.confirmed else Look.colors.urgent
    val words =
        when {
            evidence.file == null -> "文件太大，手机里只留了指纹。请自己保存好原文件"
            intact -> "和存进来的时候一样，没有改动过"
            else -> "文件和当初的指纹对不上，可能损坏了"
        }
    Card(color = tone.soft) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Glyph(if (intact) R.drawable.ic_shield else R.drawable.ic_close, tint = tone.strong)
            Text(words, color = tone.text, style = Look.text.titleSmall)
        }
        evidence.sha256?.let { digest -> SelectionContainer { Hint("SHA-256 指纹\n${digest.chunked(32).joinToString("\n")}", color = tone.text) } }
    }
}

@Composable
private fun Findings(finding: Finding, adopted: Set<String>?, actions: EvidenceActions) {
    VerdictPanel(finding.verdict, from = if (finding.review == null) "手机初查" else "工作台复核过原文件")
    finding.review?.let { review ->
        Card {
            finding.evidence.inspection?.let { Hint("手机初查时的结论：${it.verdict.label}") }
            review.note?.takeIf(String::isNotBlank)?.let { Text(it, style = Look.text.bodyMedium) }
            if (review.engine.isNotEmpty()) Hint("复核用了：${review.engine.joinToString("、")}")
        }
    }
    Section("依据") {
        if (adopted != null) Hint("勾上的会写进稿子的「鉴别情况」，连同它不能判断什么。模型估计默认不写，要写由你定")
        finding.cards.forEach { card ->
            EvidenceCardView(card, adopted = adopted?.let { card.id in it }) { on -> actions.adopt(if (on) adopted.orEmpty() + card.id else adopted.orEmpty() - card.id) }
        }
        SecondaryButton("做张核验卡发给家人", icon = R.drawable.ic_share, onClick = actions.share)
        finding.evidence.inspection?.engine?.takeIf { it.isNotEmpty() }?.let { Method(it) }
    }
}

/** 用了哪几版规则和模型。以后想照着重做一遍要靠它，平时收着。 */
@Composable
private fun Method(engine: List<String>) {
    var open by rememberSaveable { mutableStateOf(false) }
    PlainButton(if (open) "收起" else "手机上用了哪些规则和模型", color = Look.colors.inkSoft) { open = !open }
    if (open) SelectionContainer { Hint(engine.joinToString("\n")) }
}
