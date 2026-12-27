package com.lexflow.pocket.ui.home

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.desk.StepButton
import com.lexflow.pocket.desk.needsYou
import com.lexflow.pocket.desk.progressText
import com.lexflow.pocket.desk.stepText
import com.lexflow.pocket.desk.weekday
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.ui.matter.StepNote
import com.lexflow.pocket.ui.matter.toneOf
import com.lexflow.pocket.ui.parts.Avatar
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.GlyphButton
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.Tag
import com.lexflow.pocket.ui.theme.Look

class HomeActions(
    val open: (matter: String) -> Unit,
    val press: (Assessment, StepButton) -> Unit,
    val add: () -> Unit,
    val laws: () -> Unit,
    val trust: () -> Unit,
)

/** 首页：最要紧的一件事写在便签上，其余按「要处理、等兑现、了结」排好。 */
@Composable
fun HomeScreen(board: List<Assessment>, today: Day, actions: HomeActions) {
    val open = board.filter { it.matter.outcome == null }
    val first = open.filter { it.needsYou }.minByOrNull { it.matter.due ?: today } ?: open.minByOrNull { it.matter.due ?: today.plusYears(1) }
    val (acting, waiting) = open.sortedBy { it.matter.due ?: today }.partition { it.needsYou }
    var showClosed by rememberSaveable { mutableStateOf(false) }
    Box(Modifier.fillMaxSize()) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 112.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item { Masthead(today, board.fold(Money.ZERO) { sum, one -> sum + one.matter.received }, actions) }
            if (board.isEmpty()) {
                item { FirstTime() }
            } else {
                if (first == null) item { AllSettled() }
                first?.let { item(key = "first") { StepNote(it.stepText(), heading = "${it.matter.counterpart} · ${it.matter.title}") { button -> actions.press(it, button) } } }
                group("要处理", acting, actions.open)
                group("等兑现", waiting, actions.open)
                val closed = board.filter { it.matter.outcome != null }
                if (closed.isNotEmpty()) {
                    item { PlainButton(if (showClosed) "收起了结的事" else "了结的 ${closed.size} 件", color = Look.colors.inkSoft) { showClosed = !showClosed } }
                    if (showClosed) items(closed, { it.matter.id }) { MatterRow(it) { actions.open(it.matter.id) } }
                }
            }
        }
        PrimaryButton("留个底", Modifier.align(Alignment.BottomCenter).padding(bottom = 24.dp), icon = R.drawable.ic_add, onClick = actions.add)
    }
}

@Composable
private fun Masthead(today: Day, received: Money, actions: HomeActions) =
    Row(Modifier.fillMaxWidth().padding(top = 16.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("LexFlow", Modifier.semantics { heading() }, style = Look.text.displaySmall)
            Hint(listOfNotNull("${today.monthValue} 月 ${today.dayOfMonth} 日 ${weekday(today)}", "已兑现 $received".takeIf { received.cents > 0 }).joinToString(" · "))
        }
        GlyphButton(R.drawable.ic_book, "查法条", onClick = actions.laws)
        GlyphButton(R.drawable.ic_shield, "隐私与授权", onClick = actions.trust)
    }

private fun LazyListScope.group(title: String, items: List<Assessment>, open: (String) -> Unit) {
    if (items.isEmpty()) return
    item(key = title) { Text("$title  ${items.size}", Modifier.padding(top = 10.dp).semantics { heading() }, style = Look.text.titleLarge) }
    items(items, { it.matter.id }) { MatterRow(it) { open(it.matter.id) } }
}

@Composable
private fun MatterRow(assessment: Assessment, onClick: () -> Unit) {
    val matter = assessment.matter
    val tone = toneOf(matter.phase(assessment.today))
    Card(onClick = onClick) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Avatar(matter.counterpart, tone)
            Column(Modifier.weight(1f)) {
                Text(matter.title, style = Look.text.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                // 金额排不下就换行，不能截断，少看一位数就全错了。
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Hint(matter.counterpart)
                    matter.outstanding?.takeIf { it.cents > 0 }?.let { Hint("$it") }
                }
            }
            Tag(assessment.progressText(), tone)
        }
    }
}

@Composable
private fun AllSettled() =
    Card(padding = 20.dp) {
        Text("都了结了", style = Look.text.headlineSmall)
        Text("有人再答应你什么事，截个图分享过来就行。", color = Look.colors.inkSoft, style = Look.text.bodyMedium)
    }

/** 还没有记录时，说明从哪里开始。 */
@Composable
private fun FirstTime() =
    Card(padding = 20.dp) {
        Text("别人答应你的事，在这里等着兑现", style = Look.text.headlineSmall)
        Text("房东说周五退押金，老板说月底发工资，商家说三天内退款。截个图，分享给 LexFlow，到日子提醒你问一声；没兑现，再陪你一步步办。", color = Look.colors.inkSoft, style = Look.text.bodyMedium)
        listOf("在微信里截图或选中文字", "点分享，选 LexFlow", "核对一下，点「记下来」").forEachIndexed { index, step ->
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar("${index + 1}", Look.colors.pending, 28.dp)
                Text(step, style = Look.text.bodyLarge)
            }
        }
        Hint("内容只存在这台手机上，不用注册")
    }
