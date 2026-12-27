package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.R
import com.lexflow.pocket.knowledge.ActionKind
import com.lexflow.pocket.knowledge.ActionOption
import com.lexflow.pocket.knowledge.Channel
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.RankedOption
import com.lexflow.pocket.matter.taken
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.draft.GateSheet
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Glyph
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.LinkRow
import com.lexflow.pocket.ui.parts.PickSheet
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.ReasonLine
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.parts.rememberPickers
import com.lexflow.pocket.ui.theme.Look
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class OptionViewModel(private val graph: Graph, private val matter: String) : ViewModel() {
    val assessment: StateFlow<Assessment?> = graph.desk.watch(matter).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)

    /** 用户说已经办了：记下日期，并定好什么时候没动静就提醒。 */
    fun done(option: ActionOption, then: () -> Unit) {
        viewModelScope.launch {
            graph.desk.record(matter, option.taken(graph.desk.today, via(option)))
            then()
        }
    }

    private fun via(option: ActionOption): String = option.channel?.let { graph.desk.pack.channel(it)?.title } ?: "自己办的"
}

@Composable
fun OptionRoute(frame: Frame, page: Page.Option) {
    val model = model("${page.matter}/${page.option}") { OptionViewModel(frame.graph, page.matter) }
    val assessment by model.assessment.collectAsStateWithLifecycle()
    var action by remember { mutableStateOf<ExternalAction?>(null) }
    var picking by rememberSaveable { mutableStateOf(false) }
    val pickers = rememberPickers(page.matter)
    val current = assessment ?: return
    val choice = current.ranked.find { it.option.id == page.option } ?: return
    OptionScreen(
        choice,
        frame.graph.desk.pack,
        onBack = frame::back,
        onDraft = { frame.go(Page.Draft(page.matter, page.option)) },
        onKeep = { picking = true },
        onReview = { frame.go(Page.Workbench(page.matter)) },
        onAction = { action = it },
        onLaw = { frame.go(Page.Article(it)) },
        onDone = { model.done(choice.option) { frame.backTo(page.matter) } },
    )
    if (picking) PickSheet("存进来", pickers) { picking = false }
    action?.let { GateSheet(frame, it, onDismiss = { action = null }) { action = null } }
}

/** 一个办法怎么做：为什么推荐、几步、花多少钱、找谁、依据哪条。 */
@Composable
fun OptionScreen(
    choice: RankedOption,
    pack: KnowledgePack,
    onBack: () -> Unit,
    onDraft: () -> Unit,
    onKeep: () -> Unit,
    onReview: () -> Unit,
    onAction: (ExternalAction) -> Unit,
    onLaw: (String) -> Unit,
    onDone: () -> Unit,
) {
    val option = choice.option
    Column(Modifier.fillMaxSize()) {
        TopBar(option.title, onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), Arrangement.spacedBy(18.dp)) {
            Facts(option)
            if (choice.reasons.isNotEmpty()) {
                Section("为什么这么排") {
                    choice.support.forEach { ReasonLine(it.text, supports = true) }
                    choice.against.forEach { ReasonLine(it.text, supports = false) }
                }
            }
            Section("怎么做") {
                option.steps.forEachIndexed { index, step ->
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text("${index + 1}", color = Look.colors.confirmed.strong, style = Look.text.titleMedium)
                        Text(step, Modifier.weight(1f), style = Look.text.bodyLarge)
                    }
                }
            }
            option.channel?.let(pack::channel)?.let { ChannelCard(it, onAction) }
            if (option.pros.isNotEmpty() || option.cons.isNotEmpty()) {
                Section("好处和要想清楚的") {
                    option.pros.forEach { ReasonLine(it, supports = true) }
                    option.cons.forEach { ReasonLine(it, supports = false) }
                }
            }
            if (option.laws.isNotEmpty()) {
                Section("依据") { option.laws.mapNotNull { id -> pack.article(id)?.let { id to it } }.forEach { (id, article) -> LinkRow(R.drawable.ic_book, pack.cite(id).orEmpty(), article.plain) { onLaw(id) } } }
            }
        }
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(8.dp)) {
            when {
                option.draft != null -> PrimaryButton("写好给我看", Modifier.fillMaxWidth(), icon = R.drawable.ic_pen, onClick = onDraft)
                option.action == ActionKind.KEEP -> PrimaryButton("把材料存进来", Modifier.fillMaxWidth(), icon = R.drawable.ic_add, onClick = onKeep)
                option.action == ActionKind.REVIEW -> PrimaryButton("交给工作台复核", Modifier.fillMaxWidth(), icon = R.drawable.ic_laptop, onClick = onReview)
            }
            SecondaryButton(if (option.action == ActionKind.HOLD) "照做了，记一笔" else "已经办了，记一笔", Modifier.fillMaxWidth(), onClick = onDone)
        }
    }
}

@Composable
private fun Facts(option: ActionOption) =
    Card(color = Look.colors.sunk) {
        listOf("要花多少" to option.cost, "要多久" to option.effort, "等多久看结果" to if (option.waitDays > 0) "${option.waitDays} 天" else "不用等").forEach { (label, value) ->
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Hint(label, Modifier.weight(0.34f))
                Text(value, Modifier.weight(0.66f), style = Look.text.bodyMedium)
            }
        }
    }

@Composable
private fun ChannelCard(channel: Channel, onAction: (ExternalAction) -> Unit) =
    Section("找谁") {
        Card {
            Text(channel.title, style = Look.text.titleMedium)
            Text(channel.scope, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
            if (channel.prepare.isNotEmpty()) Hint("先准备好：${channel.prepare.joinToString("、")}")
            channel.note?.let {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Glyph(R.drawable.ic_clock, tint = Look.colors.inkFaint, size = 16.dp)
                    Hint(it, Modifier.weight(1f))
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                channel.phone?.let { SecondaryButton("拨 $it", icon = R.drawable.ic_phone) { onAction(ExternalAction.Dial(it, channel.title)) } }
                channel.url?.let { SecondaryButton("打开网站", icon = R.drawable.ic_globe) { onAction(ExternalAction.OpenSite(it, channel.title)) } }
            }
        }
    }
