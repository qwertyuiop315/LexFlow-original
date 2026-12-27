package com.lexflow.pocket.ui.home

import android.Manifest
import android.os.Build
import androidx.activity.compose.ReportDrawnWhen
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.PocketApp
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.matter.StepRunner
import com.lexflow.pocket.ui.matter.StepTarget
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.rememberPickers
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.emitAll
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class HomeViewModel(private val app: PocketApp) : ViewModel() {
    val steps by lazy { StepRunner(app.graph, viewModelScope) }

    /** 还没读完存档时为空：先画送检的几个入口，也免得闪一下「没有记录」。 */
    val shelf: StateFlow<Shelf?> =
        flow {
            val graph = app.ready()
            emitAll(graph.desk.board.map { Shelf(it, graph.desk.today, graph.files) })
        }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
}

@Composable
fun HomeRoute(frame: Frame, pick: Boolean) {
    val model = model { HomeViewModel(frame.app) }
    val shelf by model.shelf.collectAsStateWithLifecycle()
    val pickers = rememberPickers()
    var picked by rememberSaveable { mutableStateOf(!pick) }
    LaunchedEffect(Unit) {
        if (!picked) {
            picked = true
            pickers.media()
        }
    }
    ReportDrawnWhen { shelf != null }
    shelf?.let { ready -> AskToRemind(frame, ready.board.any { it.matter.phase == Phase.WORKING }) }
    HomeScreen(
        shelf,
        pickers,
        HomeActions(
            open = { frame.go(Page.Matter(it)) },
            press = { assessment, button ->
                val matter = assessment.matter.id
                model.steps.press(assessment, button) { target ->
                    if (target != StepTarget.Done) frame.go(Page.Matter(matter))
                    if (target is StepTarget.Option) frame.go(Page.Option(matter, target.option))
                }
            },
            laws = { frame.go(Page.Law) },
            trust = { frame.go(Page.Trust) },
        ),
    )
}

/** 开始办第一件事之后再申请通知权限，这时用户知道通知是用来做什么的。 */
@Composable
private fun AskToRemind(frame: Frame, working: Boolean) {
    var asked by rememberSaveable { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(RequestPermission()) {}
    LaunchedEffect(working) {
        if (working && !asked && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !frame.graph.notifier.allowed) {
            asked = true
            ask.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
}
