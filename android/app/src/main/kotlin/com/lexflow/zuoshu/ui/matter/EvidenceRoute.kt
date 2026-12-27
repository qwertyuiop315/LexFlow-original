package com.lexflow.zuoshu.ui.matter

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import com.lexflow.zuoshu.Graph
import com.lexflow.zuoshu.R
import com.lexflow.zuoshu.matter.Evidence
import com.lexflow.zuoshu.matter.readable
import com.lexflow.zuoshu.ui.Frame
import com.lexflow.zuoshu.ui.Page
import com.lexflow.zuoshu.ui.parts.Card
import com.lexflow.zuoshu.ui.parts.Glyph
import com.lexflow.zuoshu.ui.parts.Hint
import com.lexflow.zuoshu.ui.parts.Section
import com.lexflow.zuoshu.ui.parts.TopBar
import com.lexflow.zuoshu.ui.theme.Look
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** 解密出来的一份材料。[intact] 为假说明存档的文件被动过。 */
class OpenedEvidence(val evidence: Evidence, val image: ImageBitmap?, val intact: Boolean)

private suspend fun open(graph: Graph, page: Page.Evidence): OpenedEvidence? =
    withContext(Dispatchers.IO) {
        val evidence = graph.store.get(page.matter)?.evidence?.find { it.id == page.evidence } ?: return@withContext null
        val file = evidence.file ?: return@withContext OpenedEvidence(evidence, null, intact = true)
        val intact = graph.files.intact(file)
        val image = if (intact) graph.files.read(file).let { BitmapFactory.decodeByteArray(it, 0, it.size) }?.asImageBitmap() else null
        OpenedEvidence(evidence, image, intact)
    }

@Composable
fun EvidenceRoute(frame: Frame, page: Page.Evidence) {
    val opened by produceState<OpenedEvidence?>(null, page) { value = open(frame.graph, page) }
    opened?.let { EvidenceScreen(it, frame::back) }
}

/** 看原图，并核对它和存进来时是不是同一份。 */
@Composable
fun EvidenceScreen(opened: OpenedEvidence, onBack: () -> Unit) {
    val evidence = opened.evidence
    Column(Modifier.fillMaxSize()) {
        TopBar(evidence.title, onBack)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 40.dp), Arrangement.spacedBy(16.dp)) {
            val tone = if (opened.intact) Look.colors.confirmed else Look.colors.urgent
            Card(color = tone.soft) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Glyph(if (opened.intact) R.drawable.ic_shield else R.drawable.ic_close, tint = tone.strong)
                    Text(if (opened.intact) "和存进来的时候一样，没有改动过" else "文件和当初的指纹对不上，可能损坏了", color = tone.text, style = Look.text.titleSmall)
                }
                evidence.sha256?.let { Hint("SHA-256 指纹：${it.take(16)}…", color = tone.text) }
            }
            Hint(listOfNotNull(evidence.origin, evidence.happenedAt?.toLocalDate()?.let(::readable)).joinToString(" · "))
            opened.image?.let { Image(it, evidence.title, Modifier.fillMaxWidth().clip(Look.shapes.medium), contentScale = ContentScale.FillWidth) }
            evidence.text?.takeIf(String::isNotBlank)?.let { text ->
                Section("认出的文字") { SelectionContainer { Text(text, color = Look.colors.inkSoft, style = Look.text.bodyMedium) } }
            }
            Hint("截图方便自己核对。真要打官司，请保留原来的手机和聊天记录，不要删。")
        }
    }
}
