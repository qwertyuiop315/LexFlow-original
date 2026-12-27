package com.lexflow.pocket.ui.matter

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.R
import com.lexflow.pocket.capture.Incoming
import com.lexflow.pocket.desk.toTheEnd
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Strength
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.ElementStatus
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.SlotStatus
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.LinkRow
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Tag
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look
import java.io.IOException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class ElementViewModel(private val graph: Graph, private val matter: String) : ViewModel() {
    val assessment: StateFlow<Assessment?> = graph.desk.watch(matter).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)

    /** 正在识别哪一格的图片，以及读不出来时的说明。 */
    val busy = MutableStateFlow<String?>(null)
    val problem = MutableStateFlow<String?>(null)

    fun attach(element: String, slot: String, picture: Uri) {
        viewModelScope.launch {
            busy.value = slot
            try {
                val current = checkNotNull(graph.desk.assess(matter))
                val place = checkNotNull(current.playbook.element(element)?.evidence?.find { it.id == slot })
                toTheEnd {
                    val evidence = graph.capturer.attach(current.matter, place, Incoming(pictures = listOf(picture)))
                    val events = evidence.flatMap { listOf(MatterEvent.EvidenceAdded(it), MatterEvent.EvidencePlaced(it.id, element, slot)) }
                    graph.desk.record(matter, *events.toTypedArray())
                }
            } catch (unreadable: IOException) {
                problem.value = unreadable.message
            } finally {
                busy.value = null
            }
        }
    }

    fun skip(element: String, slot: String) {
        viewModelScope.launch { graph.desk.record(matter, MatterEvent.SlotSkipped(element, slot)) }
    }
}

@Composable
fun ElementRoute(frame: Frame, page: Page.Element) {
    val model = model("${page.matter}/${page.element}") { ElementViewModel(frame.graph, page.matter) }
    val assessment by model.assessment.collectAsStateWithLifecycle()
    val busy by model.busy.collectAsStateWithLifecycle()
    val problem by model.problem.collectAsStateWithLifecycle()
    var slot by rememberSaveable { mutableStateOf<String?>(null) }
    val pick =
        rememberLauncherForActivityResult(PickVisualMedia()) { uri ->
            val target = slot
            if (uri != null && target != null) model.attach(page.element, target, uri)
        }
    LaunchedEffect(problem) {
        problem?.let {
            frame.messages.showSnackbar(it)
            model.problem.value = null
        }
    }
    val status = assessment?.board?.elements?.find { it.element.id == page.element } ?: return
    ElementScreen(
        status,
        frame.graph.desk.pack,
        busy,
        skipped = { (page.element to it) in assessment?.matter?.skipped.orEmpty() },
        onBack = frame::back,
        onPick = {
            slot = it
            pick.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly))
        },
        onSkip = { model.skip(page.element, it) },
        onOpen = { frame.go(Page.Evidence(page.matter, it)) },
        onLaw = { frame.go(Page.Article(it)) },
    )
}

/** 一块拼图里面：哪些材料能说明这件事，去哪里找，哪份会消失。 */
@Composable
fun ElementScreen(
    status: ElementStatus,
    pack: KnowledgePack,
    busy: String?,
    skipped: (slot: String) -> Boolean,
    onBack: () -> Unit,
    onPick: (slot: String) -> Unit,
    onSkip: (slot: String) -> Unit,
    onOpen: (evidence: String) -> Unit,
    onLaw: (String) -> Unit,
) {
    Column(Modifier.fillMaxSize()) {
        TopBar("证据拼图", onBack)
        LazyColumn(contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 40.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(status.element.title, style = Look.text.headlineMedium)
                    Text(status.element.why, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
                }
            }
            items(status.slots, { it.slot.id }) { slot -> SlotCard(slot, busy == slot.slot.id, skipped(slot.slot.id), onPick, onSkip, onOpen) }
            items(status.element.laws) { id -> pack.article(id)?.let { LinkRow(R.drawable.ic_book, pack.cite(id).orEmpty(), it.plain) { onLaw(id) } } }
        }
    }
}

@Composable
private fun SlotCard(status: SlotStatus, busy: Boolean, skipped: Boolean, onPick: (String) -> Unit, onSkip: (String) -> Unit, onOpen: (String) -> Unit) {
    val slot = status.slot
    Card {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(slot.title, Modifier.weight(1f), style = Look.text.titleMedium)
            Tag(slot.strength.label, if (slot.strength == Strength.STRONG) Look.colors.confirmed else Look.colors.idle)
        }
        Text(slot.how, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
        slot.perishable?.takeIf { !status.filled }?.let { Text(it, color = Look.colors.urgent.text, style = Look.text.bodySmall) }
        status.evidence.forEach { LinkRow(R.drawable.ic_image, it.title, it.origin) { onOpen(it.id) } }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            SecondaryButton(if (busy) "正在认字…" else if (status.filled) "再加一份" else "选图存进来", enabled = !busy, icon = R.drawable.ic_image) { onPick(slot.id) }
            if (!status.filled) if (skipped) Hint("你说过拿不到") else PlainButton("拿不到", color = Look.colors.inkSoft) { onSkip(slot.id) }
        }
    }
}
