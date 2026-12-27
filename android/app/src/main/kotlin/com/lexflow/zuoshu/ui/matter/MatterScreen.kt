package com.lexflow.zuoshu.ui.matter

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
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.lexflow.zuoshu.R
import com.lexflow.zuoshu.desk.StepButton
import com.lexflow.zuoshu.desk.TimelineItem
import com.lexflow.zuoshu.desk.TimelineKind
import com.lexflow.zuoshu.desk.progressText
import com.lexflow.zuoshu.desk.remaining
import com.lexflow.zuoshu.desk.saveSoonText
import com.lexflow.zuoshu.desk.stepText
import com.lexflow.zuoshu.knowledge.StartPoint
import com.lexflow.zuoshu.knowledge.TimeLimit
import com.lexflow.zuoshu.matter.Assessment
import com.lexflow.zuoshu.matter.Change
import com.lexflow.zuoshu.matter.Deadline
import com.lexflow.zuoshu.matter.Deadlines
import com.lexflow.zuoshu.matter.Matter
import com.lexflow.zuoshu.matter.NextStep
import com.lexflow.zuoshu.matter.Outcome
import com.lexflow.zuoshu.matter.RankedOption
import com.lexflow.zuoshu.matter.readable
import com.lexflow.zuoshu.ui.parts.Avatar
import com.lexflow.zuoshu.ui.parts.Card
import com.lexflow.zuoshu.ui.parts.Dot
import com.lexflow.zuoshu.ui.parts.GlyphButton
import com.lexflow.zuoshu.ui.parts.Hint
import com.lexflow.zuoshu.ui.parts.PlainButton
import com.lexflow.zuoshu.ui.parts.Quote
import com.lexflow.zuoshu.ui.parts.ReasonLine
import com.lexflow.zuoshu.ui.parts.Section
import com.lexflow.zuoshu.ui.parts.Tag
import com.lexflow.zuoshu.ui.parts.TopBar
import com.lexflow.zuoshu.ui.theme.Look
import java.time.ZoneId

class MatterActions(
    val back: () -> Unit,
    val press: (StepButton) -> Unit,
    val option: (String) -> Unit,
    val element: (String) -> Unit,
    val evidence: (String) -> Unit,
    val helper: () -> Unit,
    val editDate: () -> Unit,
    /** 填上某个期限的起算日。 */
    val noteDate: (StartPoint) -> Unit,
    val settle: (Outcome) -> Unit,
    val reopen: () -> Unit,
    val delete: () -> Unit,
    val dismissChanges: () -> Unit,
)

/** 一件事的全部：下一步、为什么、还有哪些办法、材料齐不齐、期限到哪天、经过。 */
@Composable
fun MatterScreen(view: MatterView, changes: List<Change>, actions: MatterActions) {
    val assessment = view.assessment
    val matter = assessment.matter
    var allOptions by rememberSaveable { mutableStateOf(false) }
    val list = rememberLazyListState()
    // 办完一步或者对方有了新说法，回到最上面，先看接下来做什么。
    val happened = matter.actions.size + matter.replies.size + matter.promises.size
    var seen by rememberSaveable { mutableIntStateOf(happened) }
    LaunchedEffect(happened) {
        if (seen != happened) list.scrollToItem(0)
        seen = happened
    }
    Column(Modifier.fillMaxSize()) {
        TopBar(matter.title, actions.back) { Menu(matter, actions) }
        LazyColumn(state = list, contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 40.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
            item { Who(assessment) }
            item { StepNote(assessment.stepText(), onPress = actions.press) }
            assessment.saveSoonText()?.let { soon -> item { SaveSoon(soon, actions.press) } }
            if (changes.isNotEmpty()) {
                item { Section("跟着变了", trailing = { PlainButton("知道了", onClick = actions.dismissChanges) }) { ChangeList(changes) } }
            }
            matter.promise?.quote?.let { quote -> item { Said(matter, quote, actions) } }
            if (matter.pursuing && matter.outcome == null) {
                item {
                    val shown = if (allOptions) assessment.ranked else assessment.ranked.take(SHOWN_OPTIONS)
                    Section("有哪些办法") {
                        shown.forEach { choice -> OptionRow(choice, assessment.markOn(choice)) { actions.option(choice.option.id) } }
                        if (!allOptions && assessment.ranked.size > SHOWN_OPTIONS) PlainButton("看全部 ${assessment.ranked.size} 个办法") { allOptions = true }
                    }
                }
            }
            if (assessment.board.elements.isNotEmpty()) item { Section("证据拼图") { Puzzle(assessment.board, actions.element) } }
            val unknown = if (matter.outcome == null) Deadlines.unknown(assessment.playbook, matter) else emptyList()
            if (assessment.deadlines.isNotEmpty() || unknown.isNotEmpty()) {
                item {
                    Section("别错过的日子") {
                        assessment.deadlines.forEach { DeadlineRow(it, actions.noteDate) }
                        unknown.forEach { UnknownDeadline(it, actions.noteDate) }
                    }
                }
            }
            item { Text("经过", Modifier.semantics { heading() }, style = Look.text.titleLarge) }
            items(view.timeline) { TimelineRow(it) }
        }
    }
}

private const val SHOWN_OPTIONS = 3

@Composable
private fun Who(assessment: Assessment) {
    val matter = assessment.matter
    val tone = toneOf(matter.phase(assessment.today))
    Row(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
        Avatar(matter.counterpart, tone, 52.dp)
        Column(Modifier.weight(1f)) {
            Text(matter.outstanding?.takeIf { it.cents > 0 }?.toString() ?: matter.promise?.what ?: matter.title, style = Look.text.headlineMedium)
            Hint(listOfNotNull(matter.counterpart, matter.received.takeIf { it.cents > 0 }?.let { "已收到 $it" }).joinToString(" · "))
        }
        Tag(assessment.progressText(), tone)
    }
}

@Composable
private fun Said(matter: Matter, quote: String, actions: MatterActions) {
    val promise = matter.promise ?: return
    Section("${matter.counterpart}是这么说的") {
        Quote(quote)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Hint(listOfNotNull(promise.saidAt?.toLocalDate()?.let(::readable), promise.due?.let { "说好 ${readable(it)}" }).joinToString("，"), Modifier.weight(1f))
            promise.evidence?.takeIf { id -> matter.evidence.any { it.id == id } }?.let { id -> PlainButton("看原图") { actions.evidence(id) } }
        }
    }
}

/** 已经做了、正在等回音时，不再催着换办法。 */
private fun Assessment.markOn(choice: RankedOption): String? {
    val waiting = (next as? NextStep.WaitForReply)?.action
    return when {
        waiting != null -> (if (waiting.direct) "做了，在等回复" else "办了，在等结果").takeIf { choice.option.id == waiting.option }
        choice === best -> "现在推荐"
        else -> null
    }
}

@Composable
private fun OptionRow(choice: RankedOption, mark: String?, onClick: () -> Unit) {
    val option = choice.option
    Card(onClick = onClick) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(option.title, Modifier.weight(1f), style = Look.text.titleMedium)
            mark?.let { Tag(it, Look.colors.confirmed) }
        }
        Hint("${option.effort}  ·  ${option.cost}")
        choice.support.take(if (mark != null) 2 else 1).forEach { ReasonLine(it.text, supports = true) }
        choice.against.take(1).forEach { ReasonLine(it.text, supports = false) }
    }
}

@Composable
private fun DeadlineRow(deadline: Deadline, onNote: (StartPoint) -> Unit) {
    val limit = deadline.limit
    Card {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(limit.title, Modifier.weight(1f), style = Look.text.titleMedium)
            when {
                deadline.met -> Tag("已经赶上", Look.colors.confirmed)
                else -> Tag(remaining(deadline.daysLeft), if (deadline.daysLeft in 0..30) Look.colors.urgent else Look.colors.idle)
            }
        }
        Hint("到 ${readable(deadline.endsOn)}。${deadline.because}")
        limit.note?.let { Hint(it) }
        if (limit.from in Deadlines.ASKED) PlainButton("改${limit.from.label}") { onNote(limit.from) }
    }
}

/** 聊天里看不出从哪天算起，请用户填。没填之前不猜。 */
@Composable
private fun UnknownDeadline(limit: TimeLimit, onNote: (StartPoint) -> Unit) =
    Card {
        Text(limit.title, style = Look.text.titleMedium)
        Hint("要知道${limit.from.label}是几号，才算得出到哪天截止")
        limit.note?.let { Hint(it) }
        PlainButton("填${limit.from.label}") { onNote(limit.from) }
    }

@Composable
private fun TimelineRow(item: TimelineItem) {
    val color =
        when (item.kind) {
            TimelineKind.THEM -> Look.colors.pending.strong
            TimelineKind.ME -> Look.colors.confirmed.strong
            TimelineKind.NOTE -> Look.colors.idle.strong
        }
    val at = item.at.atZone(ZoneId.systemDefault())
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Dot(color, Modifier.padding(top = 8.dp))
        Column(Modifier.weight(1f)) {
            Text(item.title, style = Look.text.bodyLarge)
            item.quote?.takeIf(String::isNotBlank)?.let { Hint("「$it」") }
            Hint("%d 月 %d 日 %02d:%02d".format(at.monthValue, at.dayOfMonth, at.hour, at.minute))
        }
    }
}

@Composable
private fun Menu(matter: Matter, actions: MatterActions) {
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
                entry("已经兑现了") { actions.press(StepButton.Kept) }
                entry("请人帮忙看看", actions.helper)
                entry("改约定的日子", actions.editDate)
                entry("谈妥了，不用再追") { actions.settle(Outcome.AGREED) }
                entry("算了，不追了") { actions.settle(Outcome.DROPPED) }
            } else {
                entry("重新打开", actions.reopen)
            }
            entry("删除这件事") { deleting = true }
        }
    }
    if (deleting) {
        AlertDialog(
            onDismissRequest = { deleting = false },
            containerColor = Look.colors.card,
            title = { Text("删除「${matter.title}」？", style = Look.text.titleLarge) },
            text = { Text("记录和存下的原图会一起删掉，找不回来。", style = Look.text.bodyMedium) },
            confirmButton = {
                PlainButton("删除", color = Look.colors.urgent.text) {
                    deleting = false
                    actions.delete()
                }
            },
            dismissButton = { PlainButton("留着") { deleting = false } },
        )
    }
}
