package com.lexflow.zuoshu.ui.capture

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.lexflow.zuoshu.capture.CaptureForm
import com.lexflow.zuoshu.capture.CaptureState
import com.lexflow.zuoshu.capture.Captured
import com.lexflow.zuoshu.desk.monthDay
import com.lexflow.zuoshu.desk.shortDay
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.matter.Intake
import com.lexflow.zuoshu.matter.Matter
import com.lexflow.zuoshu.model.Certainty
import com.lexflow.zuoshu.model.Day
import com.lexflow.zuoshu.model.DueDate
import com.lexflow.zuoshu.model.PromiseCandidate
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.model.SpeechAct
import com.lexflow.zuoshu.ui.parts.Card
import com.lexflow.zuoshu.ui.parts.Choices
import com.lexflow.zuoshu.ui.parts.DayField
import com.lexflow.zuoshu.ui.parts.Field
import com.lexflow.zuoshu.ui.parts.Hint
import com.lexflow.zuoshu.ui.parts.PlainButton
import com.lexflow.zuoshu.ui.parts.PrimaryButton
import com.lexflow.zuoshu.ui.parts.Quote
import com.lexflow.zuoshu.ui.parts.ReasonLine
import com.lexflow.zuoshu.ui.parts.Tag
import com.lexflow.zuoshu.ui.parts.ToggleChip
import com.lexflow.zuoshu.ui.theme.Look

/** 核对识别结果。每一项都能改，用户点了「记下来」才会保存。 */
@Composable
fun ReviewView(state: CaptureState.Review, playbooks: List<Playbook>, today: Day, actions: CaptureActions) {
    val form = state.form
    Column {
        Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(14.dp)) {
            state.captured?.let { Belongs(form, it, state.others, actions) }
            if (form.follows) FollowUp(form, state.captured, today, actions) else NewMatter(form, state.captured, playbooks, today, actions)
            state.captured?.let { Proves(form, it, actions) }
        }
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(6.dp)) {
            PrimaryButton(saveLabel(form, today), Modifier.fillMaxWidth(), form.complete, onClick = actions.save)
            if (!form.complete) Hint(missing(form))
        }
    }
}

private fun saveLabel(form: CaptureForm, today: Day): String {
    val due = form.promise?.due
    return when {
        form.follows && form.act == null && form.promise == null -> "存进这件事"
        form.follows && due == null -> "记下来，看看怎么应对"
        due != null && due > today -> "记下来，${shortDay(due, today)}提醒我"
        else -> "记下来"
    }
}

private fun missing(form: CaptureForm): String =
    when {
        form.amountUnclear -> "金额看不懂，写成 2800 这样就行"
        form.counterpart.isBlank() -> "还没填对方是谁"
        form.promise?.what.isNullOrBlank() -> "还没写答应了什么"
        else -> "还没填是什么事"
    }

/** 是新事还是旧事的后续，认错了可以改。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Belongs(form: CaptureForm, captured: Captured, others: List<Matter>, actions: CaptureActions) {
    val guess = captured.proposal.continues
    var choosing by rememberSaveable { mutableStateOf(false) }
    if (guess != null) {
        Card(color = Look.colors.confirmed.soft) {
            Text("这是「${guess.matter.title}」的后续", color = Look.colors.confirmed.text, style = Look.text.titleMedium)
            Text(guess.reasons.joinToString("；"), color = Look.colors.confirmed.text, style = Look.text.bodySmall)
            PlainButton("不是，另起一件") { actions.attachTo(null) }
        }
    } else if (others.isNotEmpty()) {
        if (choosing) {
            Hint("它是哪件事的后续？")
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                others.forEach { matter -> ToggleChip("${matter.counterpart} · ${matter.title}", checked = false) { actions.attachTo(matter) } }
            }
        } else {
            PlainButton(if (form.follows) "换一件事" else "这是以前某件事的后续？点这里选") { choosing = true }
        }
    }
}

@Composable
private fun NewMatter(form: CaptureForm, captured: Captured?, playbooks: List<Playbook>, today: Day, actions: CaptureActions) {
    val proposal = captured?.proposal
    val promises = proposal?.promises.orEmpty()
    val candidate = promises.find { it.quote == form.promise?.quote }
    if (captured != null && !captured.chat) {
        Hint("这张图不像聊天。可以当成合同、转账记录这类材料，存进一件事里")
    }
    proposal?.saysDone?.let { Quote(it, tone = Look.colors.confirmed) }
    if (promises.size > 1) {
        Hint("聊天里有 ${promises.size} 处像是答应了什么，留哪一个？")
        Choices(promises, candidate, ::brief) { actions.edit(form.choose(Intake.promise(it, checkNotNull(proposal).transcript))) }
    }
    if (candidate != null) {
        Evidence(captured, candidate, today)
    } else if (captured != null && captured.chat && promises.isEmpty()) {
        Hint("没找到明确答应的话。可以自己写上，也可以只把聊天存下来")
    }
    PromiseFields(form, today, actions)
    WhatKind(form, playbooks, actions)
}

private fun brief(candidate: PromiseCandidate): String =
    listOfNotNull("你".takeIf { candidate.by == Speaker.ME }, candidate.what, candidate.amount?.toString()).joinToString(" ")

/** 原话在截图上的位置，以及为什么认为这是答应。 */
@Composable
private fun Evidence(captured: Captured?, candidate: PromiseCandidate, today: Day) {
    val message = captured?.proposal?.transcript?.messages?.getOrNull(candidate.messageIndex)
    val picture = message?.let { captured.pictures.getOrNull(it.imageIndex) }
    val box = message?.box
    if (picture != null && box != null) Snippet(picture.image, box) else Quote(candidate.quote)
    candidate.reasons.forEach { ReasonLine(it, supports = true) }
    candidate.due?.let { due -> explain(due, today)?.let { ReasonLine(it, supports = due.certainty == Certainty.EXACT) } }
    candidate.condition?.let { ReasonLine("有个前提：$it", supports = false) }
}

/** 「周五前」是怎么换算成日期的。直接写了日期的不用解释。 */
private fun explain(due: DueDate, today: Day): String? =
    when {
        due.certainty == Certainty.APPROXIMATE -> "${due.explanation}，先填 ${monthDay(due.date, today)}"
        due.explanation.startsWith("写明") -> null
        else -> "「${due.phrase}」是${due.explanation}，${monthDay(due.date, today)}"
    }

@Composable
private fun PromiseFields(form: CaptureForm, today: Day, actions: CaptureActions) {
    val promise = form.promise
    val mine = promise?.by == Speaker.ME
    Field(form.counterpart, if (mine) "你答应了谁" else "谁答应的") { actions.edit(form.copy(counterpart = it)) }
    if (promise == null) {
        PlainButton("自己写上答应了什么") { actions.edit(CaptureForm.blank(form.playbook, form.counterpart)) }
        return
    }
    Field(promise.what, "答应了什么") { actions.edit(form.copy(promise = promise.copy(what = it))) }
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp), Alignment.Top) {
        Field(form.amountText, "多少钱（可不填）", Modifier.weight(1f)) { actions.edit(form.copy(amountText = it)) }
        DayField(promise.due, "哪天之前", today, Modifier.weight(1f)) { actions.edit(form.dueOn(it)) }
    }
    if (promise.certainty == Certainty.APPROXIMATE && promise.due != null) {
        Tag("「${promise.duePhrase}」是大概的说法，日子请你确认一下", Look.colors.pending)
    }
}

@Composable
private fun WhatKind(form: CaptureForm, playbooks: List<Playbook>, actions: CaptureActions) {
    Hint("属于哪类事？没兑现时按这一类给你办法")
    Choices(playbooks, form.playbook, { if (it.id == "other") "其他" else it.subject }, onSelect = actions.classify)
}

/** 旧事的后续：对方这次是什么意思，有没有给新日子。 */
@Composable
private fun FollowUp(form: CaptureForm, captured: Captured?, today: Day, actions: CaptureActions) {
    val reply = captured?.proposal?.reply
    if (reply == null) {
        Hint("没有看到对方新说的话，会把这份内容当作材料存进去")
    } else {
        Quote(reply.text)
        Text("对方的意思是", style = Look.text.titleSmall)
        Choices(MEANINGS, form.act, SpeechAct::label) { actions.edit(form.copy(act = it)) }
        reply.reasons.forEach { ReasonLine(it, supports = true) }
    }
    val promise = form.promise ?: return
    Text("对方给了新日子", style = Look.text.titleSmall)
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp), Alignment.Top) {
        Field(form.amountText, "多少钱", Modifier.weight(1f)) { actions.edit(form.copy(amountText = it)) }
        DayField(promise.due, "哪天之前", today, Modifier.weight(1f)) { actions.edit(form.dueOn(it)) }
    }
    PlainButton("不接受这个日子，继续按原来的办") { actions.edit(form.choose(null)) }
}

private val MEANINGS = listOf(SpeechAct.PROMISE, SpeechAct.DELAY, SpeechAct.PARTIAL, SpeechAct.REFUSE, SpeechAct.DENY, SpeechAct.ADMIT, SpeechAct.INFORM)

/** 顺手把这份材料放进证据拼图。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Proves(form: CaptureForm, captured: Captured, actions: CaptureActions) {
    val guesses = captured.placements.filter { guess -> form.playbook.element(guess.element.id) != null }
    if (guesses.isEmpty()) return
    Hint("以后用得上：这份材料能说明")
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        guesses.forEach { guess ->
            val place = guess.element.id to guess.slot.id
            ToggleChip(guess.element.title, place in form.placed) { checked -> actions.edit(form.copy(placed = if (checked) form.placed + place else form.placed - place)) }
        }
    }
}
