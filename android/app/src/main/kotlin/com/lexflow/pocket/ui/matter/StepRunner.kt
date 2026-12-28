package com.lexflow.pocket.ui.matter

import com.lexflow.pocket.Graph
import com.lexflow.pocket.desk.StepButton
import com.lexflow.pocket.desk.toTheEnd
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Change
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Outcome
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** 点了「下一步」上的按钮后，还需要界面配合做什么。 */
sealed interface StepTarget {
    /** 已经记下了，留在当前页。 */
    data object Done : StepTarget

    data object ChooseSituation : StepTarget

    data object AddReply : StepTarget

    data class AddEvidence(val element: String) : StepTarget

    data class Option(val option: String) : StepTarget
}

/** 执行「下一步」上的按钮。首页和事项页点的是同一套按钮，写在一处。 */
class StepRunner(private val graph: Graph, private val scope: CoroutineScope) {
    private val changed = MutableStateFlow<List<Change>>(emptyList())

    /** 刚才那一步带来的变化。 */
    val changes: StateFlow<List<Change>> = changed.asStateFlow()

    fun press(assessment: Assessment, button: StepButton, then: (StepTarget) -> Unit) {
        val target =
            when (button) {
                is StepButton.ChooseSituation -> StepTarget.ChooseSituation
                is StepButton.AddReply -> StepTarget.AddReply
                is StepButton.AddEvidence -> StepTarget.AddEvidence(button.element)
                is StepButton.OpenOption -> StepTarget.Option(button.option)
                is StepButton.Solved -> StepTarget.Done.also { settle(assessment, Outcome.SOLVED) }
                is StepButton.SkipEvidence -> StepTarget.Done.also { record(assessment, MatterEvent.SlotSkipped(button.element, button.slot)) }
                is StepButton.Choose -> StepTarget.Done.also { record(assessment, MatterEvent.QuestionAnswered(button.question, button.choice)) }
            }
        then(target)
    }

    fun record(assessment: Assessment, vararg events: MatterEvent) {
        scope.launch {
            changed.value =
                toTheEnd { graph.desk.record(assessment.matter.id, *events).also { graph.notifier.cancel(assessment.matter.id) } }
        }
    }

    fun settle(assessment: Assessment, outcome: Outcome, note: String? = null) = record(assessment, MatterEvent.Settled(outcome, assessment.today, note))

    fun clearChanges() {
        changed.value = emptyList()
    }
}
