package com.lexflow.pocket.ui.draft

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.input.OffsetMapping
import androidx.compose.ui.text.input.TransformedText
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.knowledge.DraftForm
import com.lexflow.pocket.knowledge.FactField
import com.lexflow.pocket.knowledge.Position
import com.lexflow.pocket.knowledge.Tone
import com.lexflow.pocket.matter.Issue
import com.lexflow.pocket.matter.Severity
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Choices
import com.lexflow.pocket.ui.parts.DeleteDialog
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.ReasonLine
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.ToggleChip
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look

class DraftActions(
    val back: () -> Unit,
    val edit: (String) -> Unit,
    val compose: (Tone, List<Position>) -> Unit,
    val fill: (FactField) -> Unit,
    val polish: () -> Unit,
    val send: () -> Unit,
    val pdf: () -> Unit,
    val done: () -> Unit,
)

/** 写稿页。稿子只用记录里有的事实，用户随便改；改出问题的地方当场标出来。 */
@Composable
fun DraftScreen(view: DraftView, actions: DraftActions, canDial: Boolean) {
    val draft = view.draft
    val form = view.template.form
    // 换语气、改要求都会重写整篇。自己动手改过的，先问一句。
    var rewriting by remember { mutableStateOf<(() -> Unit)?>(null) }
    val compose = { tone: Tone, positions: List<Position> ->
        if (draft.editedByUser) rewriting = { actions.compose(tone, positions) } else actions.compose(tone, positions)
    }
    rewriting?.let { rewrite ->
        DeleteDialog(
            "重新写一遍？",
            "你在稿子里改过的地方会丢掉。",
            "重新写",
            onKeep = { rewriting = null },
            onDelete = {
                rewriting = null
                rewrite()
            },
        )
    }
    Column(Modifier.fillMaxSize().imePadding()) {
        TopBar(draft.title, actions.back)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 4.dp), Arrangement.spacedBy(14.dp)) {
            if (view.template.tones.size > 1) Choices(view.template.tones.keys.toList(), draft.tone, Tone::label) { compose(it, view.positions) }
            if (form == DraftForm.DOCUMENT) Positions(view, compose)
            // 稿子一旦自己动手改过，再填会冲掉改动，这一栏就收起来。
            if (view.missing.isNotEmpty() && !draft.editedByUser) Missing(view.missing, actions.fill)
            Editor(draft.text, view.issues, locked = view.polishing, actions.edit)
            view.notes.forEach { ReasonLine(it, supports = true) }
            if (view.issues.isEmpty()) Hint("金额、日期和法条都核对过了，和记录一致")
            view.issues.distinctBy { it.message }.forEach { Notice(it.message, blocking = it.severity == Severity.MUST_FIX) }
            if (view.cloud != null) {
                SecondaryButton(if (view.polishing) "正在改写…" else "请云端润色", enabled = !view.polishing, icon = R.drawable.ic_spark, onClick = actions.polish)
            }
        }
        Row(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            when (form) {
                DraftForm.MESSAGE -> PrimaryButton("核对后发送", Modifier.fillMaxWidth(), icon = R.drawable.ic_share, onClick = actions.send)
                DraftForm.DOCUMENT -> {
                    SecondaryButton("发文字", Modifier.weight(1f), onClick = actions.send)
                    PrimaryButton("存成 PDF", Modifier.weight(1f), onClick = actions.pdf)
                }
                DraftForm.CALL_SCRIPT -> {
                    SecondaryButton("打完了", Modifier.weight(1f), onClick = actions.done)
                    if (canDial) PrimaryButton("去拨号", Modifier.weight(1f), icon = R.drawable.ic_phone, onClick = actions.send)
                }
            }
        }
    }
}

/** 稿子里要用、还没填的事实。空着也能写，稿子里会留出要补的地方。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Missing(facts: List<FactField>, onFill: (FactField) -> Unit) =
    Card(color = Look.colors.pending.soft) {
        Text("先填这几项，稿子会更准", color = Look.colors.pending.text, style = Look.text.titleSmall)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            facts.forEach { fact -> SecondaryButton(fact.label, icon = R.drawable.ic_add) { onFill(fact) } }
        }
    }

/** 正式文书里提哪些要求。有材料支撑的默认写上。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Positions(view: DraftView, compose: (Tone, List<Position>) -> Unit) =
    Section("写进去的要求") {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            view.playbook.positions.forEach { position ->
                val chosen = view.positions.any { it.id == position.id }
                ToggleChip(position.title, chosen) { on ->
                    // 按剧本里的顺序写，不按点选的先后。
                    compose(view.draft.tone, view.playbook.positions.filter { if (it.id == position.id) on else it in view.positions })
                }
            }
        }
        view.positions.mapNotNull { it.note }.forEach { Hint(it) }
    }

@Composable
private fun Editor(text: String, issues: List<Issue>, locked: Boolean, onChange: (String) -> Unit) {
    val marks = Marks(issues, Look.colors.urgent.soft, Look.colors.pending.soft)
    OutlinedTextField(
        text,
        onChange,
        Modifier.fillMaxWidth().semantics { contentDescription = "稿子，可以直接改" },
        // 等云端改写的时候先别动，不然回来的稿子会盖掉刚改的。
        readOnly = locked,
        textStyle = Look.text.bodyLarge,
        visualTransformation = remember(marks) { marks },
        shape = Look.shapes.large,
        colors =
            OutlinedTextFieldDefaults.colors(
                unfocusedBorderColor = Look.colors.line,
                focusedBorderColor = Look.colors.confirmed.strong,
                unfocusedContainerColor = Look.colors.card,
                focusedContainerColor = Look.colors.card,
            ),
    )
}

/** 在稿子里直接标出有问题的字。 */
private data class Marks(val issues: List<Issue>, val blocking: Color, val warning: Color) : VisualTransformation {
    override fun filter(text: AnnotatedString): TransformedText {
        val marked =
            buildAnnotatedString {
                append(text)
                issues.filter { it.span.end <= text.length }.forEach {
                    addStyle(SpanStyle(background = if (it.severity == Severity.MUST_FIX) blocking else warning), it.span.start, it.span.end)
                }
            }
        return TransformedText(marked, OffsetMapping.Identity)
    }
}
