package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.desk.StepButton
import com.lexflow.pocket.desk.TimelineItem
import com.lexflow.pocket.desk.TimelineKind
import com.lexflow.pocket.desk.saveSoonText
import com.lexflow.pocket.desk.stepText
import com.lexflow.pocket.knowledge.FactField
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.Change
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.Outcome
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.ui.parts.DeleteDialog
import com.lexflow.pocket.ui.parts.Dot
import com.lexflow.pocket.ui.parts.GlyphButton
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look
import java.time.ZoneId

class MatterActions(
    val back: () -> Unit,
    val press: (StepButton) -> Unit,
    val option: (String) -> Unit,
    val element: (String) -> Unit,
    val evidence: (String) -> Unit,
    val law: (String) -> Unit,
    val case: (String) -> Unit,
    val workbench: () -> Unit,
    val add: () -> Unit,
    val situation: () -> Unit,
    val answer: (question: String, choice: String) -> Unit,
    val edit: (FactField) -> Unit,
    val settle: (Outcome) -> Unit,
    val reopen: () -> Unit,
    val delete: () -> Unit,
    val dismissChanges: () -> Unit,
)

/** 事项页的几个标签。只是看过、还没说清处境的，没有「办法」。 */
private enum class Side(val label: String) {
    ANALYSIS("分析"),
    WAYS("办法"),
    MATERIALS("材料"),
    COURSE("经过"),
}

/** 一件事的全部：最该做的一步放最上面，下面分开讲法律上怎么看、有哪些办法、材料齐不齐、走到哪了。 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun MatterScreen(view: MatterView, changes: List<Change>, pack: KnowledgePack, files: EvidenceFiles, actions: MatterActions) {
    val assessment = view.assessment
    val matter = assessment.matter
    val sides = if (matter.phase == Phase.LOOKED) Side.entries - Side.WAYS else Side.entries
    var side by rememberSaveable { mutableStateOf(Side.ANALYSIS) }
    val shown = side.takeIf { it in sides } ?: Side.ANALYSIS
    val list = rememberLazyListState()
    // 办完一步或者对方有了新说法，回到最上面，先看接下来做什么。
    val happened = matter.actions.size + matter.replies.size + matter.advice.size
    var seen by rememberSaveable { mutableIntStateOf(happened) }
    LaunchedEffect(happened) {
        if (seen != happened) list.scrollToItem(0)
        seen = happened
    }
    Column(Modifier.fillMaxSize()) {
        TopBar(matter.title, actions.back) { Menu(matter, view.shared, actions) }
        LazyColumn(state = list, contentPadding = PaddingValues(bottom = 40.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            item { StepNote(assessment.stepText(), Modifier.side(), onPress = actions.press) }
            assessment.saveSoonText()?.let { soon -> item { Box(Modifier.side()) { SaveSoon(soon, actions.press) } } }
            if (changes.isNotEmpty()) {
                item { Section("跟着变了", Modifier.side(), trailing = { PlainButton("知道了", onClick = actions.dismissChanges) }) { ChangeList(changes) } }
            }
            stickyHeader { Sides(sides, shown) { side = it } }
            when (shown) {
                Side.ANALYSIS -> analysis(assessment, pack, files, actions)
                Side.WAYS -> ways(assessment, actions)
                Side.MATERIALS -> materials(assessment, files, actions)
                Side.COURSE -> items(view.timeline) { TimelineRow(it, Modifier.side()) }
            }
        }
    }
}

/** 标签栏要占满整行，其余内容两边留白。 */
internal fun Modifier.side() = padding(horizontal = 20.dp)

@Composable
private fun Sides(sides: List<Side>, shown: Side, onShow: (Side) -> Unit) =
    PrimaryTabRow(sides.indexOf(shown), containerColor = Look.colors.background, contentColor = Look.colors.ink) {
        sides.forEach { side ->
            Tab(side == shown, { onShow(side) }, text = { Text(side.label, color = if (side == shown) Look.colors.ink else Look.colors.inkSoft, style = Look.text.titleSmall) })
        }
    }

@Composable
private fun TimelineRow(item: TimelineItem, modifier: Modifier) {
    val color =
        when (item.kind) {
            TimelineKind.THEM -> Look.colors.pending.strong
            TimelineKind.ME -> Look.colors.confirmed.strong
            TimelineKind.NOTE -> Look.colors.idle.strong
        }
    val at = item.at.atZone(ZoneId.systemDefault())
    Row(modifier, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Dot(color, Modifier.padding(top = 8.dp))
        Column(Modifier.weight(1f)) {
            Text(item.title, style = Look.text.bodyLarge)
            item.quote?.takeIf(String::isNotBlank)?.let { Hint("「$it」") }
            Hint("%d 月 %d 日 %02d:%02d".format(at.monthValue, at.dayOfMonth, at.hour, at.minute))
        }
    }
}

@Composable
private fun Menu(matter: Matter, shared: Boolean, actions: MatterActions) {
    var open by rememberSaveable { mutableStateOf(false) }
    var deleting by rememberSaveable { mutableStateOf(false) }

    @Composable
    fun entry(text: String, action: () -> Unit) =
        DropdownMenuItem(
            { Text(text) },
            onClick = {
                open = false
                action()
            },
        )
    Box {
        GlyphButton(R.drawable.ic_more, "更多") { open = true }
        DropdownMenu(open, { open = false }, containerColor = Look.colors.card) {
            if (matter.outcome == null) {
                entry("交给工作台复核", actions.workbench)
                if (matter.phase == Phase.WORKING) {
                    entry("换一类处境", actions.situation)
                    entry("解决了") { actions.settle(Outcome.SOLVED) }
                    entry("谈妥了，不用再追") { actions.settle(Outcome.AGREED) }
                    entry("算了，不追了") { actions.settle(Outcome.DROPPED) }
                }
            } else {
                entry("重新打开", actions.reopen)
            }
            entry("删除") { deleting = true }
        }
    }
    if (deleting) {
        val server = if (shared) "交给工作台的那份也会从服务器上删；连不上服务器的话，它最晚三天后自动删除。" else ""
        DeleteDialog("删除「${matter.title}」？", "记录和存下的原文件会一起删掉，找不回来。$server", "删除", onKeep = { deleting = false }, onDelete = actions.delete)
    }
}
