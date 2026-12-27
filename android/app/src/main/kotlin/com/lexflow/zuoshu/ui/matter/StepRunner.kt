package com.lexflow.zuoshu.ui.matter

import com.lexflow.zuoshu.Graph
import com.lexflow.zuoshu.desk.StepButton
import com.lexflow.zuoshu.desk.keptEvents
import com.lexflow.zuoshu.desk.toTheEnd
import com.lexflow.zuoshu.matter.Assessment
import com.lexflow.zuoshu.matter.Change
import com.lexflow.zuoshu.matter.MatterEvent
import com.lexflow.zuoshu.matter.Outcome
import com.lexflow.zuoshu.model.Money
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** 点了「下一步」上的按钮后，还需要界面配合做什么。 */
sealed interface StepTarget {
    /** 已经记下了，或者由 [OutcomeDialog] 接着问，留在当前页。 */
    data object Done : StepTarget

    /** 没兑现，要开始办了，去看有哪些办法。 */
    data object Pursue : StepTarget

    data object EditDate : StepTarget

    data object AddReply : StepTarget

    data class AddEvidence(val element: String, val slot: String) : StepTarget

    data class Option(val option: String) : StepTarget
}

/** 执行「下一步」上的按钮。首页和事项页点的是同一套按钮，写在一处。 */
class StepRunner(private val graph: Graph, private val scope: CoroutineScope) {
    private val asking = MutableStateFlow<Assessment?>(null)

    /** 正在问「收到多少」的那件事。 */
    val settling: StateFlow<Assessment?> = asking.asStateFlow()

    private val changed = MutableStateFlow<List<Change>>(emptyList())

    /** 刚才那一步带来的变化。 */
    val changes: StateFlow<List<Change>> = changed.asStateFlow()

    fun press(assessment: Assessment, button: StepButton, then: (StepTarget) -> Unit) {
        when (button) {
            is StepButton.Kept -> if (assessment.matter.outstanding == null) kept(assessment) else asking.value = assessment
            is StepButton.NotYet, is StepButton.StartNow -> record(assessment, MatterEvent.PursuitStarted)
            is StepButton.Tomorrow -> record(assessment, MatterEvent.Snoozed(assessment.today.plusDays(1)))
            is StepButton.SkipEvidence -> record(assessment, MatterEvent.SlotSkipped(button.element, button.slot))
            is StepButton.Choose -> record(assessment, MatterEvent.QuestionAnswered(button.question, button.choice))
            is StepButton.SetDate, is StepButton.AddReply, is StepButton.AddEvidence, is StepButton.OpenOption -> Unit
        }
        then(targetOf(button))
    }

    private fun targetOf(button: StepButton): StepTarget =
        when (button) {
            is StepButton.NotYet, is StepButton.StartNow -> StepTarget.Pursue
            is StepButton.SetDate -> StepTarget.EditDate
            is StepButton.AddReply -> StepTarget.AddReply
            is StepButton.AddEvidence -> StepTarget.AddEvidence(button.element, button.slot)
            is StepButton.OpenOption -> StepTarget.Option(button.option)
            is StepButton.Kept, is StepButton.Tomorrow, is StepButton.SkipEvidence, is StepButton.Choose -> StepTarget.Done
        }

    fun record(assessment: Assessment, vararg events: MatterEvent) {
        scope.launch {
            changed.value =
                toTheEnd { graph.desk.record(assessment.matter.id, *events).also { graph.notifier.cancel(assessment.matter.id) } }
        }
    }

    fun kept(assessment: Assessment) {
        asking.value = null
        record(assessment, *assessment.keptEvents())
    }

    /** 只收到一部分：记下来，继续追剩下的。 */
    fun partly(assessment: Assessment, amount: Money) {
        asking.value = null
        record(assessment, MatterEvent.PaymentReceived(amount, assessment.today), MatterEvent.PursuitStarted)
    }

    fun settle(assessment: Assessment, outcome: Outcome, note: String? = null) = record(assessment, MatterEvent.Settled(outcome, assessment.today, note))

    fun dismiss() {
        asking.value = null
    }

    fun clearChanges() {
        changed.value = emptyList()
    }
}
