package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.desk.Timeline
import com.lexflow.pocket.desk.TimelineItem
import com.lexflow.pocket.desk.other
import com.lexflow.pocket.desk.toTheEnd
import com.lexflow.pocket.knowledge.FactField
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Intake
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.Page
import com.lexflow.pocket.ui.check.Situations
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.PickSheet
import com.lexflow.pocket.ui.parts.rememberPickers
import com.lexflow.pocket.ui.theme.Look
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

/** 事项页要显示的全部内容。[situations] 是按内容像不像排好的处境，[shared] 表示正交给工作台看着。 */
data class MatterView(val assessment: Assessment, val timeline: List<TimelineItem>, val situations: List<Playbook>, val shared: Boolean)

class MatterViewModel(private val graph: Graph, private val id: String) : ViewModel() {
    val steps = StepRunner(graph, viewModelScope)

    val view: StateFlow<MatterView?> =
        graph.desk.watch(id)
            .map { found -> found?.let { MatterView(it, timeline(it), situations(it.matter), shared = graph.handoff.ticket(id) != null) } }
            .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)

    private suspend fun timeline(assessment: Assessment): List<TimelineItem> =
        Timeline(graph.desk.pack, assessment.playbook, assessment.other).of(graph.desk.history(id))

    private fun situations(matter: Matter): List<Playbook> {
        val pack = graph.desk.pack
        val seen = matter.finding?.evidence ?: return pack.playbooks
        val inspection = seen.inspection ?: return pack.playbooks
        return pack.rank(seen.text.orEmpty(), inspection.media, inspection.ploys)
    }

    /** 说清处境，或者换一类。已有的材料重新放进拼图。 */
    fun pursue(assessment: Assessment, playbook: Playbook) {
        viewModelScope.launch {
            val events = graph.reader.compare { Intake(graph.desk.pack, it).pursue(assessment.matter, playbook) }
            steps.record(assessment, *events.toTypedArray())
        }
    }

    /** 连同原文件一起删掉，不留备份。 */
    fun delete(assessment: Assessment, then: () -> Unit) {
        viewModelScope.launch {
            toTheEnd { graph.erase(assessment.matter) }
            then()
        }
    }
}

@Composable
fun MatterRoute(frame: Frame, page: Page.Matter) {
    val model = model(page.matter) { MatterViewModel(frame.graph, page.matter) }
    val view by model.view.collectAsStateWithLifecycle()
    val changes by model.steps.changes.collectAsStateWithLifecycle()
    val pickers = rememberPickers(page.matter)
    var adding by rememberSaveable { mutableStateOf<String?>(null) }
    var choosing by rememberSaveable { mutableStateOf(false) }
    var editing by remember { mutableStateOf<FactField?>(null) }
    val current = view ?: return
    val assessment = current.assessment
    MatterScreen(
        current,
        changes,
        frame.graph.desk.pack,
        frame.graph.files,
        MatterActions(
            back = frame::back,
            press = { button ->
                model.steps.press(assessment, button) { target ->
                    when (target) {
                        is StepTarget.Done -> Unit
                        is StepTarget.ChooseSituation -> choosing = true
                        is StepTarget.AddReply -> adding = "对方怎么说的？"
                        is StepTarget.AddEvidence -> frame.go(Page.Element(page.matter, target.element))
                        is StepTarget.Option -> frame.go(Page.Option(page.matter, target.option))
                    }
                }
            },
            option = { frame.go(Page.Option(page.matter, it)) },
            element = { frame.go(Page.Element(page.matter, it)) },
            evidence = { frame.go(Page.Evidence(page.matter, it)) },
            law = { frame.go(Page.Article(it)) },
            case = { frame.go(Page.Case(it)) },
            workbench = { frame.go(Page.Workbench(page.matter)) },
            add = { adding = "要补什么材料？" },
            situation = { choosing = true },
            answer = { question, choice -> model.steps.record(assessment, MatterEvent.QuestionAnswered(question, choice)) },
            edit = { editing = it },
            settle = { outcome -> model.steps.settle(assessment, outcome) },
            reopen = { model.steps.record(assessment, MatterEvent.Reopened) },
            delete = { model.delete(assessment, frame::back) },
            dismissChanges = model.steps::clearChanges,
        ),
    )
    adding?.let { title -> PickSheet(title, pickers) { adding = null } }
    editing?.let { fact ->
        FactDialog(fact, assessment, onDismiss = { editing = null }) { event ->
            editing = null
            model.steps.record(assessment, event)
        }
    }
    if (choosing) {
        SituationSheet(current.situations, onDismiss = { choosing = false }) {
            choosing = false
            model.pursue(assessment, it)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SituationSheet(playbooks: List<Playbook>, onDismiss: () -> Unit, onChoose: (Playbook) -> Unit) =
    ModalBottomSheet(onDismiss, containerColor = Look.colors.background) {
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 24.dp), Arrangement.spacedBy(10.dp)) {
            Text("这件事和你有什么关系？", style = Look.text.titleLarge)
            Situations(playbooks, onChoose = onChoose)
        }
    }
