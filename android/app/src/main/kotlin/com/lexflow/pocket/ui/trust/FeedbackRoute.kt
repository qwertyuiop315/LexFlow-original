package com.lexflow.pocket.ui.trust

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.desk.Usage
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.draft.GateSheet
import com.lexflow.pocket.ui.parts.Choices
import com.lexflow.pocket.ui.parts.Field
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.SwitchRow
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look

/** 系统可用性量表（SUS）的十道题，单数题是正着问，双数题是反着问。 */
internal val STATEMENTS =
    listOf(
        "我愿意经常用它",
        "我觉得它复杂得没必要",
        "我觉得它用起来简单",
        "我得有懂的人帮忙才会用",
        "我觉得各个功能配合得好",
        "我觉得前后很多地方不一致",
        "大多数人很快就能学会用它",
        "我觉得它用起来很别扭",
        "用的时候我心里有底",
        "用之前我得先学很多东西",
    )

private val DEGREES = listOf(1, 2, 3, 4, 5)

/** 按量表规则折算成百分制：单数题减 1，双数题用 5 减，加起来乘 2.5。 */
internal fun susScore(answers: Map<Int, Int>): Double? =
    if (answers.size < STATEMENTS.size) null else answers.entries.sumOf { (index, degree) -> if (index % 2 == 0) degree - 1 else 5 - degree } * 2.5

@Composable
fun FeedbackRoute(frame: Frame) {
    val usage by produceState(Usage()) { value = Usage.load(frame.graph.notes) }
    var sending by remember { mutableStateOf<ExternalAction?>(null) }
    FeedbackScreen(usage, frame::back) { sending = ExternalAction.SendText(it, "发给 LexFlow 的开发团队") }
    sending?.let { action ->
        GateSheet(frame, action, onDismiss = { sending = null }) {
            sending = null
            frame.back()
        }
    }
}

/** 试用反馈。内容不会自动上传，由用户看过之后自己发给团队。 */
@Composable
fun FeedbackScreen(usage: Usage, onBack: () -> Unit, onSend: (String) -> Unit) {
    val answers = remember { mutableStateMapOf<Int, Int>() }
    var stuck by rememberSaveable { mutableStateOf("") }
    var wanted by rememberSaveable { mutableStateOf("") }
    var withUsage by rememberSaveable { mutableStateOf(true) }
    Column(Modifier.fillMaxSize()) {
        TopBar("试用反馈", onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), Arrangement.spacedBy(18.dp)) {
            Hint("1 是很不同意，5 是很同意。凭第一感觉选就好")
            STATEMENTS.forEachIndexed { index, statement ->
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("${index + 1}. $statement", style = Look.text.bodyLarge)
                    Choices(DEGREES, answers[index], Int::toString) { answers[index] = it }
                }
            }
            Section("想多说两句") {
                Field(stuck, "哪一步卡住了，当时在做什么", singleLine = false) { stuck = it }
                Field(wanted, "还想让它帮你做什么", singleLine = false) { wanted = it }
                SwitchRow("附上使用统计", "只有次数和用时，没有任何内容：${usage.summary()}", withUsage) { withUsage = it }
            }
        }
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(6.dp)) {
            val score = susScore(answers)
            if (score == null) Hint("还有 ${STATEMENTS.size - answers.size} 题没选")
            PrimaryButton("看看要发的内容", Modifier.fillMaxWidth(), score != null) { onSend(report(answers, score, stuck, wanted, usage.takeIf { withUsage })) }
        }
    }
}

private fun report(answers: Map<Int, Int>, score: Double?, stuck: String, wanted: String, usage: Usage?): String =
    listOfNotNull(
        "LexFlow 试用反馈",
        "可用性量表：$score 分（${STATEMENTS.indices.joinToString(" ") { answers[it].toString() }}）",
        stuck.trim().ifEmpty { null }?.let { "卡住的地方：$it" },
        wanted.trim().ifEmpty { null }?.let { "还想要：$it" },
        usage?.let { "使用统计：${it.summary()}" },
    ).joinToString("\n")
