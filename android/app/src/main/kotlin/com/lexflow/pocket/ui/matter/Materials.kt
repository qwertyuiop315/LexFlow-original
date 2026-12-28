package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.Finding
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.StoredThumb
import com.lexflow.pocket.ui.parts.Tag
import com.lexflow.pocket.ui.parts.toneOf
import com.lexflow.pocket.ui.theme.Look

/** 「材料」：要证明的事齐不齐、存下的每一份、写稿要用的事实。 */
internal fun LazyListScope.materials(assessment: Assessment, files: EvidenceFiles, actions: MatterActions) {
    val matter = assessment.matter
    if (matter.phase != Phase.LOOKED && assessment.board.elements.isNotEmpty()) {
        item {
            Section("证据拼图", Modifier.side()) {
                Hint("每块是一件要说清楚的事。点开看要哪些材料、去哪里找")
                Puzzle(assessment.board, actions.element)
            }
        }
    }
    item {
        Section("存下的材料", Modifier.side()) {
            matter.evidence.forEach { evidence -> EvidenceRow(evidence, matter.findings.find { it.evidence.id == evidence.id }, files) { actions.evidence(evidence.id) } }
            SecondaryButton("补一份材料", icon = R.drawable.ic_add, onClick = actions.add)
        }
    }
    if (matter.phase != Phase.LOOKED) item { Section("写稿子要用的", Modifier.side()) { FactList(assessment, actions.edit) } }
}

@Composable
private fun EvidenceRow(evidence: Evidence, finding: Finding?, files: EvidenceFiles, onClick: () -> Unit) =
    Card(onClick = onClick, padding = 12.dp) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            StoredThumb(files, evidence.preview, evidence.inspection?.media, 48.dp)
            Column(Modifier.weight(1f)) {
                Text(evidence.title, maxLines = 2, overflow = TextOverflow.Ellipsis, style = Look.text.titleSmall)
                Hint(evidence.origin)
            }
            finding?.let { Tag(it.verdict.label, toneOf(it.verdict)) }
        }
    }
