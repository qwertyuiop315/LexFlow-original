package com.lexflow.pocket.ui.home

import android.Manifest
import android.os.Build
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
import com.lexflow.pocket.Graph
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.matter.StepRunner
import com.lexflow.pocket.ui.matter.StepTarget
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.rememberPickers
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class HomeViewModel(graph: Graph) : ViewModel() {
    val steps = StepRunner(graph, viewModelScope)

    /** 还没读完存档时为空，避免先闪一下「没有记录」。 */
    val board: StateFlow<List<Assessment>?> = graph.desk.board.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
}

@Composable
fun HomeRoute(frame: Frame, pick: Boolean) {
    val model = model { HomeViewModel(frame.graph) }
    val board by model.board.collectAsStateWithLifecycle()
    val pickers = rememberPickers()
    var picked by rememberSaveable { mutableStateOf(!pick) }
    LaunchedEffect(Unit) {
        if (!picked) {
            picked = true
            pickers.media()
        }
    }
    val assessments = board ?: return
    AskToRemind(frame, assessments.any { it.matter.phase == Phase.WORKING })
    HomeScreen(
        assessments,
        frame.graph.desk.today,
        frame.graph.files,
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
