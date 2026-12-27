package com.lexflow.pocket.ui.law

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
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
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.knowledge.Precedent
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.draft.GateSheet
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look

@Composable
fun CaseRoute(frame: Frame, page: Page.Case) {
    var opening by remember { mutableStateOf<ExternalAction?>(null) }
    val case = frame.graph.desk.pack.case(page.id) ?: return
    CaseScreen(case, frame::back) { opening = it }
    opening?.let { action -> GateSheet(frame, action, onDismiss = { opening = null }) { opening = null } }
}

/** 一个真实案例。法院怎么说的是原文摘录，对你有什么用是我们写的，分开放。 */
@Composable
fun CaseScreen(case: Precedent, onBack: () -> Unit, onAction: (ExternalAction) -> Unit) {
    Column(Modifier.fillMaxSize()) {
        TopBar("真实案例", onBack)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 40.dp), Arrangement.spacedBy(18.dp)) {
            Text(case.title, style = Look.text.headlineSmall)
            Section("对你有什么用") { Text(case.lesson, style = Look.text.bodyLarge) }
            Section("发生了什么") { Text(case.facts, color = Look.colors.inkSoft, style = Look.text.bodyMedium) }
            Section("法院怎么说（原文）") {
                SelectionContainer { Text(case.holding, Modifier.fillMaxWidth().background(Look.colors.sunk, Look.shapes.medium).padding(16.dp), style = Look.text.bodyLarge) }
            }
            Section("结果") { Text(case.result, color = Look.colors.inkSoft, style = Look.text.bodyMedium) }
            Section("从哪里来") {
                Hint(listOfNotNull(case.issuer, case.number, "${case.publishedOn} 发布").joinToString(" · "))
                Hint("每个案子的情况不一样，相近不等于结果会一样")
                SecondaryButton("看官方页面", icon = R.drawable.ic_globe) { onAction(ExternalAction.OpenSite(case.url, "${case.issuer}官方页面")) }
            }
        }
    }
}
