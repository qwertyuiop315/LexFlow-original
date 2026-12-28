package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Precedent
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Finding
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Dot
import com.lexflow.pocket.ui.parts.Glyph
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.StoredThumb
import com.lexflow.pocket.ui.parts.VerdictPanel
import com.lexflow.pocket.ui.parts.toneOf
import com.lexflow.pocket.ui.theme.Look

/** 「分析」：鉴别出了什么，它在这件事里管什么用，法律上怎么看，相近的案子怎么判的。 */
internal fun LazyListScope.analysis(assessment: Assessment, pack: KnowledgePack, files: EvidenceFiles, actions: MatterActions) {
    val matter = assessment.matter
    val playbook = assessment.playbook
    val finding = matter.finding
    if (finding == null) {
        item { Card(Modifier.side()) { Hint("还没有鉴别过的内容。把可疑的图片、视频或录音补进来，分析会更准") } }
    } else {
        item { Seen(finding, matter.findings.size, files, actions) }
    }
    assessment.role?.let { role ->
        item {
            Section("这个结果在这件事里管什么用", Modifier.side()) {
                Card(color = finding?.let { toneOf(it.verdict).soft } ?: Look.colors.sunk) {
                    Text(role.title, style = Look.text.titleMedium)
                    Text(role.text, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
                    LawLinks(role.laws, pack, actions.law)
                }
            }
        }
    }
    if (assessment.nature.isNotEmpty()) {
        item {
            Section("法律上怎么看", Modifier.side()) {
                assessment.nature.forEach { nature ->
                    Card {
                        Text(nature.title, style = Look.text.titleMedium)
                        Text(nature.text, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
                        LawLinks(nature.laws, pack, actions.law)
                    }
                }
            }
        }
    }
    val cases = pack.casesOf(playbook)
    if (cases.isNotEmpty()) {
        item { Section("相近的真实案子", Modifier.side()) { cases.forEach { case -> CaseRow(case) { actions.case(case.id) } } } }
    }
    val advice = if (matter.phase == Phase.LOOKED) playbook.prevention else playbook.cautions
    if (advice.isNotEmpty()) {
        item { Section(if (matter.phase == Phase.LOOKED) "以后怎么防" else "要留心的", Modifier.side()) { Card { advice.forEach { Bullet(it) } } } }
    }
    item { Hint("这是办事参考，不是法律意见。事情复杂或金额大，请打 12348 或者找律师。", Modifier.side()) }
}

/** 依据最硬的那份材料。复核过的写明是谁看的。 */
@Composable
private fun Seen(finding: Finding, count: Int, files: EvidenceFiles, actions: MatterActions) =
    Column(Modifier.side(), Arrangement.spacedBy(10.dp)) {
        VerdictPanel(finding.verdict, from = if (finding.review == null) "手机初查" else "工作台复核过原文件")
        Card(onClick = { actions.evidence(finding.evidence.id) }, padding = 12.dp) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                StoredThumb(files, finding.evidence.preview, finding.evidence.inspection?.media, 52.dp)
                Column(Modifier.weight(1f)) {
                    Text(finding.cards.firstOrNull()?.observation ?: finding.evidence.title, maxLines = 3, overflow = TextOverflow.Ellipsis, style = Look.text.bodyMedium)
                    Hint(if (count > 1) "看全部依据，另有 ${count - 1} 份在「材料」里" else "看全部依据")
                }
                Glyph(R.drawable.ic_forward, tint = Look.colors.inkFaint, size = 18.dp)
            }
        }
    }

/** 引到的条文，点开看原文。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun LawLinks(laws: List<String>, pack: KnowledgePack, onLaw: (String) -> Unit) {
    if (laws.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
        laws.mapNotNull { id -> pack.cite(id)?.let { id to it } }.forEach { (id, name) -> PlainButton(name.replace("中华人民共和国", "")) { onLaw(id) } }
    }
}

@Composable
internal fun CaseRow(case: Precedent, onClick: () -> Unit) =
    Card(onClick = onClick) {
        Text(case.title, style = Look.text.titleMedium)
        Text(case.lesson, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
        Hint("${case.issuer} · ${case.publishedOn}")
    }

@Composable
internal fun Bullet(text: String) =
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Dot(Look.colors.pending.strong, Modifier.padding(top = 8.dp))
        Text(text, Modifier.weight(1f), color = Look.colors.inkSoft, style = Look.text.bodyMedium)
    }
