package com.lexflow.pocket.ui.matter

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickMultipleVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.desk.Timeline
import com.lexflow.pocket.desk.TimelineItem
import com.lexflow.pocket.desk.toTheEnd
import com.lexflow.pocket.knowledge.StartPoint
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Promise
import com.lexflow.pocket.model.Certainty
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.home.AddSheet
import com.lexflow.pocket.ui.home.capture
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.DayDialog
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

/** 事项页要显示的全部内容。[shared] 表示正交给帮手看着。 */
data class MatterView(val assessment: Assessment, val timeline: List<TimelineItem>, val shared: Boolean)

class MatterViewModel(private val graph: Graph, private val id: String) : ViewModel() {
    val steps = StepRunner(graph, viewModelScope)

    val view: StateFlow<MatterView?> =
        graph.desk.watch(id)
            .map { found -> found?.let { MatterView(it, timeline(it), shared = graph.handoff.ticket(id) != null) } }
            .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)

    private suspend fun timeline(assessment: Assessment): List<TimelineItem> =
        Timeline(graph.desk.pack, assessment.playbook, assessment.matter.counterpart).of(graph.desk.history(id))

    /** 从通知上点了「还没有」进来，直接开始处理。 */
    fun startIfOverdue() {
        viewModelScope.launch {
            val assessment = graph.desk.watch(id).first() ?: return@launch
            if (!assessment.matter.pursuing && assessment.matter.outcome == null) steps.record(assessment, MatterEvent.PursuitStarted)
        }
    }

    fun setDue(assessment: Assessment, day: Day?) {
        val promise: Promise = assessment.matter.promise ?: return
        steps.record(assessment, MatterEvent.PromiseCorrected(promise.copy(due = day, certainty = Certainty.EXACT)))
    }

    /** 连同原图一起删掉，不留备份。 */
    fun delete(assessment: Assessment, then: () -> Unit) {
        viewModelScope.launch {
            toTheEnd { graph.erase(assessment.matter) }
            then()
        }
    }
}

@Composable
fun MatterRoute(frame: Frame, page: Page.Matter) {
    val context = LocalContext.current
    val model = model(page.matter) { MatterViewModel(frame.graph, page.matter) }
    val view by model.view.collectAsStateWithLifecycle()
    val changes by model.steps.changes.collectAsStateWithLifecycle()
    val settling by model.steps.settling.collectAsStateWithLifecycle()
    var replying by rememberSaveable { mutableStateOf(false) }
    var dating by rememberSaveable { mutableStateOf(false) }
    var noting by rememberSaveable { mutableStateOf<StartPoint?>(null) }
    var started by rememberSaveable { mutableStateOf(!page.notKept) }
    val pictures = rememberLauncherForActivityResult(PickMultipleVisualMedia()) { uris -> if (uris.isNotEmpty()) context.capture(uris, matter = page.matter) }
    LaunchedEffect(Unit) {
        if (!started) {
            started = true
            model.startIfOverdue()
        }
    }
    val current = view ?: return
    val assessment = current.assessment
    MatterScreen(
        current,
        changes,
        MatterActions(
            back = frame::back,
            press = { button ->
                model.steps.press(assessment, button) { target ->
                    when (target) {
                        is StepTarget.Done, is StepTarget.Pursue -> Unit
                        is StepTarget.EditDate -> dating = true
                        is StepTarget.AddReply -> replying = true
                        is StepTarget.AddEvidence -> frame.go(Page.Element(page.matter, target.element))
                        is StepTarget.Option -> frame.go(Page.Option(page.matter, target.option))
                    }
                }
            },
            option = { frame.go(Page.Option(page.matter, it)) },
            element = { frame.go(Page.Element(page.matter, it)) },
            evidence = { frame.go(Page.Evidence(page.matter, it)) },
            helper = { frame.go(Page.Helper(page.matter)) },
            editDate = { dating = true },
            noteDate = { noting = it },
            settle = { outcome -> model.steps.settle(assessment, outcome) },
            reopen = { model.steps.record(assessment, MatterEvent.Reopened) },
            delete = { model.delete(assessment, frame::back) },
            dismissChanges = model.steps::clearChanges,
        ),
    )
    settling?.let { OutcomeDialog(it, model.steps) }
    if (dating) {
        DayDialog(assessment.matter.due, assessment.today, onDismiss = { dating = false }) { day ->
            dating = false
            model.setDue(assessment, day)
        }
    }
    noting?.let { point ->
        DayDialog(assessment.matter.dates[point], assessment.today, onDismiss = { noting = null }, none = "先不填") { day ->
            noting = null
            day?.let { model.steps.record(assessment, MatterEvent.DateNoted(point, it)) }
        }
    }
    if (replying) {
        AddSheet(
            matter = page.matter,
            onDismiss = { replying = false },
            onPictures = {
                replying = false
                pictures.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly))
            },
        )
    }
}
