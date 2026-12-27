package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import com.lexflow.pocket.knowledge.EvidenceKind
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
import com.lexflow.pocket.ui.parts.GlyphButton
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.LinkRow
import com.lexflow.pocket.ui.parts.PickSheet
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Tag
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.parts.iconOf
import com.lexflow.pocket.ui.parts.rememberPickers
import com.lexflow.pocket.ui.theme.Look
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class ElementViewModel(private val graph: Graph, private val matter: String) : ViewModel() {
    val assessment: StateFlow<Assessment?> = graph.desk.watch(matter).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)

    fun takeOut(evidence: String, element: String, slot: String) {
        viewModelScope.launch { graph.desk.record(matter, MatterEvent.EvidenceTakenOut(evidence, element, slot)) }
    }

    fun skip(element: String, slot: String) {
        viewModelScope.launch { graph.desk.record(matter, MatterEvent.SlotSkipped(element, slot)) }
    }
}

@Composable
fun ElementRoute(frame: Frame, page: Page.Element) {
    val model = model("${page.matter}/${page.element}") { ElementViewModel(frame.graph, page.matter) }
    val assessment by model.assessment.collectAsStateWithLifecycle()
    var slot by rememberSaveable { mutableStateOf<String?>(null) }
    var picking by rememberSaveable { mutableStateOf(false) }
    val pickers = rememberPickers(page.matter, slot?.let { page.element to it })
    val status = assessment?.board?.elements?.find { it.element.id == page.element } ?: return
    ElementScreen(
        status,
        frame.graph.desk.pack,
        skipped = { (page.element to it) in assessment?.matter?.skipped.orEmpty() },
        onBack = frame::back,
        onPick = {
            slot = it
            picking = true
        },
        onSkip = { model.skip(page.element, it) },
        onTakeOut = { evidence, from -> model.takeOut(evidence, page.element, from) },
        onOpen = { frame.go(Page.Evidence(page.matter, it)) },
        onLaw = { frame.go(Page.Article(it)) },
    )
    if (picking) PickSheet("存进这一格", pickers) { picking = false }
}

/** 一块拼图里面：哪些材料能说明这件事，去哪里找，哪份会消失。 */
@Composable
fun ElementScreen(
    status: ElementStatus,
    pack: KnowledgePack,
    skipped: (slot: String) -> Boolean,
    onBack: () -> Unit,
    onPick: (slot: String) -> Unit,
    onSkip: (slot: String) -> Unit,
    onTakeOut: (evidence: String, slot: String) -> Unit,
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
            items(status.slots, { it.slot.id }) { slot ->
                if (EvidenceKind.FINDING in slot.slot.kinds) FindingSlot(slot, onOpen) else SlotCard(slot, skipped(slot.slot.id), onPick, onSkip, onTakeOut, onOpen)
            }
            if (status.slots.any { it.filled && EvidenceKind.FINDING !in it.slot.kinds }) item { Hint("存进来的材料，应用会按内容先放好。放错了就点叉，从那一格拿出来，材料还在") }
            items(status.element.laws) { id -> pack.article(id)?.let { LinkRow(R.drawable.ic_book, pack.cite(id).orEmpty(), it.plain) { onLaw(id) } } }
        }
    }
}

@Composable
private fun SlotCard(status: SlotStatus, skipped: Boolean, onPick: (String) -> Unit, onSkip: (String) -> Unit, onTakeOut: (String, String) -> Unit, onOpen: (String) -> Unit) {
    val slot = status.slot
    Card {
        SlotTitle(status)
        slot.perishable?.takeIf { !status.filled }?.let { Text(it, color = Look.colors.urgent.text, style = Look.text.bodySmall) }
        status.evidence.forEach { item ->
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                LinkRow(iconOf(item.inspection?.media), item.title, item.origin, Modifier.weight(1f)) { onOpen(item.id) }
                GlyphButton(R.drawable.ic_close, "从这一格拿出来") { onTakeOut(item.id, slot.id) }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            SecondaryButton(if (status.filled) "再加一份" else "存进来", icon = R.drawable.ic_add) { onPick(slot.id) }
            if (!status.filled) if (skipped) Hint("你说过拿不到") else PlainButton("拿不到", color = Look.colors.inkSoft) { onSkip(slot.id) }
        }
    }
}

/** 收鉴别结果的那一格，自动填，不用用户存。只有模型线索时力度也只算较弱。 */
@Composable
private fun FindingSlot(status: SlotStatus, onOpen: (String) -> Unit) =
    Card {
        SlotTitle(status)
        if (status.filled) status.evidence.forEach { LinkRow(iconOf(it.inspection?.media), it.title, it.inspection?.verdict?.label) { onOpen(it.id) } } else Hint("现有的鉴别结果还说明不了这件事")
    }

@Composable
private fun SlotTitle(status: SlotStatus) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(status.slot.title, Modifier.weight(1f), style = Look.text.titleMedium)
        Tag(status.strength.label, if (status.strength == Strength.STRONG) Look.colors.confirmed else Look.colors.idle)
    }
    Text(status.slot.how, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
}
