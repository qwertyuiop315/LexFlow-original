package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.desk.StepButton
import com.lexflow.pocket.desk.StepText
import com.lexflow.pocket.desk.needsYou
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Change
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Dot
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.StickyNote
import com.lexflow.pocket.ui.parts.toneOf
import com.lexflow.pocket.ui.theme.Look
import com.lexflow.pocket.ui.theme.Tone

/** 因为新情况跟着变的地方，每条都说明原因。 */
@Composable
fun ChangeList(changes: List<Change>) =
    Card {
        changes.forEach { change ->
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Dot(Look.colors.pending.strong, Modifier.padding(top = 8.dp))
                Column {
                    Text(change.title, style = Look.text.titleSmall)
                    if (change.because.isNotBlank()) Hint(change.because)
                }
            }
        }
    }

/** 便签下面的一条提醒：有材料要趁早存。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SaveSoon(step: StepText, onPress: (StepButton) -> Unit) =
    Card {
        Text(step.title, style = Look.text.titleMedium)
        step.detail?.let { Hint(it) }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
            step.buttons.forEachIndexed { index, button -> PlainButton(button.label, color = if (index == 0) Look.colors.confirmed.text else Look.colors.inkSoft) { onPress(button) } }
        }
    }

/** 便签上写着现在最该做的一件事。[heading] 说明是哪件事，在事项页里不用写。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun StepNote(step: StepText, modifier: Modifier = Modifier, heading: String? = null, onPress: (StepButton) -> Unit) =
    StickyNote(modifier) {
        val ink = Look.colors.onNote
        heading?.let { Text(it, color = ink.copy(alpha = 0.72f), style = Look.text.titleSmall) }
        Text(step.title, color = ink, style = Look.text.headlineSmall)
        step.detail?.let { Text(it, color = ink.copy(alpha = 0.82f), style = Look.text.bodyMedium) }
        FlowRow(Modifier.padding(top = 4.dp), Arrangement.spacedBy(8.dp), Arrangement.spacedBy(8.dp)) {
            // 问题的几个选项没有主次，其余情况第一个是推荐的。
            val choices = step.buttons.all { it is StepButton.Choose }
            step.buttons.forEachIndexed { index, button ->
                if (index == 0 && !choices) PrimaryButton(button.label) { onPress(button) } else SecondaryButton(button.label) { onPress(button) }
            }
        }
    }

/** 列表标签的颜色：要处理的用红，等着的用蓝，看过的按鉴别结论。 */
@Composable
fun toneOf(assessment: Assessment): Tone =
    when (assessment.matter.phase) {
        Phase.LOOKED -> toneOf(assessment.matter.finding?.verdict ?: Verdict.UNCLEAR)
        Phase.WORKING -> if (assessment.needsYou) Look.colors.urgent else Look.colors.confirmed
        Phase.CLOSED -> Look.colors.idle
    }
