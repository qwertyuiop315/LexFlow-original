package com.lexflow.pocket.ui.law

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.R
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.LawHit
import com.lexflow.pocket.matter.LawSearch
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.draft.GateSheet
import com.lexflow.pocket.ui.matter.CaseRow
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Field
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.mapLatest
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

/** 查法条的结果。[hits] 为空时明说没找到，不拿不相干的凑数。 */
data class LawResults(val question: String, val hits: List<LawHit>)

@OptIn(FlowPreview::class, ExperimentalCoroutinesApi::class)
class LawViewModel(graph: Graph) : ViewModel() {
    val question = MutableStateFlow("")
    val results: StateFlow<LawResults?> =
        question
            .debounce(350.milliseconds)
            .mapLatest { text -> if (text.trim().length < 2) null else LawResults(text, graph.reader.compare { LawSearch(graph.desk.pack, it).search(text.trim()) }) }
            .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)

    init {
        // 头一次查要把全部条文先读一遍，手机上要两三秒。打开页面就开始读，用户打完字正好接上。
        viewModelScope.launch { graph.reader.compare { LawSearch(graph.desk.pack, it).search("换脸") } }
    }
}

@Composable
fun LawRoute(frame: Frame) {
    val model = model { LawViewModel(frame.graph) }
    val question by model.question.collectAsStateWithLifecycle()
    val results by model.results.collectAsStateWithLifecycle()
    LawScreen(frame.graph.desk.pack, frame.graph.desk.today, question, results, onAsk = { model.question.value = it }, onBack = frame::back, onCase = { frame.go(Page.Case(it)) }) { frame.go(Page.Article(it)) }
}

/** 用大白话查法条。只在随身的法规库里找，离线也能用。 */
@Composable
fun LawScreen(pack: KnowledgePack, today: Day, question: String, results: LawResults?, onAsk: (String) -> Unit, onBack: () -> Unit, onCase: (String) -> Unit, onOpen: (String) -> Unit) {
    Column(Modifier.fillMaxSize()) {
        TopBar("查法条和案例", onBack)
        LazyColumn(contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 40.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item { Field(question, "用平常的话问，比如：别人用我的脸做视频", onChange = onAsk) }
            if (results == null) {
                item { AboutLibrary(pack, today) }
                if (pack.caseList.isNotEmpty()) item { Text("真实案例", Modifier.padding(top = 6.dp).semantics { heading() }, style = Look.text.titleLarge) }
                items(pack.caseList, { it.id }) { case -> CaseRow(case) { onCase(case.id) } }
            } else if (results.hits.isEmpty()) {
                item { Hint("法规库里没有找到对得上的条文。换个说法试试，或者打 12348 问一问，免费") }
            } else {
                items(results.hits, { it.article.id }) { hit ->
                    Card(onClick = { onOpen(hit.article.id) }) {
                        Text(pack.cite(hit.article.id).orEmpty(), style = Look.text.titleMedium)
                        Text(hit.article.plain, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
                    }
                }
            }
        }
    }
}

@Composable
private fun AboutLibrary(pack: KnowledgePack, today: Day) =
    Card(color = Look.colors.sunk) {
        Text("随身带着 ${pack.lawList.size} 部法规里的 ${pack.articleCount} 条", style = Look.text.titleMedium)
        Hint("条文从政府和法院官网取来，逐字保留。最近一次核对：${readable(pack.checkedAt)}")
        ReviewDue(pack, today)
    }

/** 太久没有核对时提醒一句。查法条页和条文页都要写，有人会从办法里直接点进条文。 */
@Composable
private fun ReviewDue(pack: KnowledgePack, today: Day) {
    if (pack.needsReview(today)) Text("离上次核对有一阵子了，用之前请点开官网看看有没有修改", color = Look.colors.urgent.text, style = Look.text.bodySmall)
}

@Composable
fun ArticleRoute(frame: Frame, page: Page.Article) {
    var opening by remember { mutableStateOf<ExternalAction?>(null) }
    ArticleScreen(frame.graph.desk.pack, frame.graph.desk.today, page.id, frame::back) { opening = it }
    opening?.let { action -> GateSheet(frame, action, onDismiss = { opening = null }) { opening = null } }
}

/** 一条条文：官方原文和我们的解释分开放，能回到官网核对。 */
@Composable
fun ArticleScreen(pack: KnowledgePack, today: Day, id: String, onBack: () -> Unit, onAction: (ExternalAction) -> Unit) {
    val article = pack.article(id) ?: return
    val law = pack.lawOf(article)
    Column(Modifier.fillMaxSize()) {
        TopBar(article.label, onBack)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 40.dp), Arrangement.spacedBy(18.dp)) {
            Text("《${law.title}》${article.label}", style = Look.text.headlineSmall)
            Section("说的是什么") { Text(article.plain, style = Look.text.bodyLarge) }
            Section("原文") {
                SelectionContainer {
                    Text(article.text, Modifier.fillMaxWidth().background(Look.colors.sunk, Look.shapes.medium).padding(16.dp), style = Look.text.bodyLarge)
                }
            }
            Section("从哪里来") {
                Hint(listOfNotNull(law.issuer, law.number, "${law.effectiveFrom} 起施行", law.status).joinToString(" · "))
                law.note?.let { Hint(it) }
                Hint("取自官网的时间：${law.retrievedAt.take(10)}，网页指纹 ${law.sha256.take(12)}…")
                ReviewDue(pack, today)
                SecondaryButton("去官网核对", icon = R.drawable.ic_globe) { onAction(ExternalAction.OpenSite(law.url, "${law.title}官方页面")) }
            }
        }
    }
}
