package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.desk.remaining
import com.lexflow.pocket.knowledge.FactField
import com.lexflow.pocket.knowledge.TimeLimit
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Deadline
import com.lexflow.pocket.matter.NextStep
import com.lexflow.pocket.matter.RankedOption
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Choices
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.ReasonLine
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.Tag
import com.lexflow.pocket.ui.theme.Look

/** 「办法」：排好序的办法、别错过的日子、会影响排序的几个问题。改一个回答，排序马上跟着变。 */
internal fun LazyListScope.ways(assessment: Assessment, actions: MatterActions) {
    val matter = assessment.matter
    val playbook = assessment.playbook
    items(assessment.ranked, { "way-${it.option.id}" }) { choice -> Box(Modifier.side()) { OptionRow(choice, assessment.markOn(choice)) { actions.option(choice.option.id) } } }
    val unknown = playbook.timeLimits.filter { limit -> assessment.deadlines.none { it.limit.id == limit.id } }
    if (assessment.deadlines.isNotEmpty() || unknown.isNotEmpty()) {
        item {
            Section("别错过的日子", Modifier.side()) {
                assessment.deadlines.forEach { DeadlineRow(it, playbook.fact(it.limit.from), actions.edit) }
                unknown.forEach { UnknownDeadline(it, playbook.fact(it.from), actions.edit) }
            }
        }
    }
    if (playbook.questions.isNotEmpty() && matter.outcome == null) {
        item {
            Section("办法是按这些排的", Modifier.side()) {
                playbook.questions.forEach { question ->
                    Card {
                        Text(question.text, style = Look.text.titleMedium)
                        Choices(question.options, question.options.find { it.id == matter.answers[question.id] }, { it.label }) { actions.answer(question.id, it.id) }
                        Hint(question.why)
                    }
                }
            }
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
private fun DeadlineRow(deadline: Deadline, from: FactField?, onEdit: (FactField) -> Unit) {
    val limit = deadline.limit
    Card {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(limit.title, Modifier.weight(1f), style = Look.text.titleMedium)
            if (deadline.met) Tag("已经赶上", Look.colors.confirmed) else Tag(remaining(deadline.daysLeft), if (deadline.daysLeft in 0..30) Look.colors.urgent else Look.colors.idle)
        }
        Hint("到 ${readable(deadline.endsOn)}。${deadline.because}")
        limit.note?.let { Hint(it) }
        from?.let { fact -> PlainButton("改「${fact.label}」") { onEdit(fact) } }
    }
}

/** 不知道从哪天算起的，请用户填。没填之前不猜。 */
@Composable
private fun UnknownDeadline(limit: TimeLimit, from: FactField?, onEdit: (FactField) -> Unit) {
    val fact = from ?: return
    Card {
        Text(limit.title, style = Look.text.titleMedium)
        Hint("填了「${fact.label}」，才算得出到哪天截止")
        limit.note?.let { Hint(it) }
        PlainButton("填「${fact.label}」") { onEdit(fact) }
    }
}
