package com.lexflow.pocket.desk

import com.lexflow.pocket.knowledge.ActionKind
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.NextStep
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.model.Day
import java.time.format.TextStyle
import java.time.temporal.ChronoUnit
import java.util.Locale
import kotlin.math.abs

/** 「下一步」上的按钮。 */
sealed interface StepButton {
    val label: String

    data object ChooseSituation : StepButton {
        override val label = "选一个"
    }

    data object Solved : StepButton {
        override val label = "已经解决了"
    }

    data object AddReply : StepButton {
        override val label = "对方回话了"
    }

    data class AddEvidence(val element: String, val slot: String) : StepButton {
        override val label = "存进来"
    }

    data class SkipEvidence(val element: String, val slot: String) : StepButton {
        override val label = "这份拿不到"
    }

    data class Choose(val question: String, val choice: String, override val label: String) : StepButton

    data class OpenOption(val option: String, override val label: String) : StepButton
}

/** 下一步写成人话。首页、事项页、小组件和通知用同一份说法。[buttons] 第一个是推荐的。 */
data class StepText(val title: String, val detail: String?, val buttons: List<StepButton>)

/** 对方的称呼。不知道是谁时，用剧本里的说法，如「发布者」。 */
val Assessment.other: String get() = matter.counterpart ?: playbook.counterparty

fun Assessment.stepText(): StepText =
    when (val step = next) {
        is NextStep.ChooseSituation -> StepText("这件事和你有什么关系？", "选一下，告诉你法律上怎么看、接下来怎么办", listOf(StepButton.ChooseSituation))
        is NextStep.AnswerReply -> answer(step)
        is NextStep.WaitForReply -> {
            val whom = if (step.action.direct) "等${other}回话" else "已经${playbook.option(step.action.option)?.title.orEmpty()}，等结果"
            StepText("$whom，到${after(step.until)}", "到时候还没动静，会提醒你走下一步", listOf(StepButton.AddReply, StepButton.Solved))
        }
        is NextStep.MindDeadline ->
            StepText("${step.deadline.limit.title}还剩 ${step.deadline.daysLeft} 天", step.deadline.because, listOfNotNull(best?.let { StepButton.OpenOption(it.option.id, "看看现在怎么办") }))
        is NextStep.Answer -> StepText(step.question.text, step.question.why, step.question.options.map { StepButton.Choose(step.question.id, it.id, it.label) })
        is NextStep.Act -> {
            val option = step.choice.option
            StepText(option.title, step.choice.support.firstOrNull()?.text, listOf(StepButton.OpenOption(option.id, doing(option.action)), StepButton.AddReply))
        }
        is NextStep.WaitForResult ->
            StepText("眼下先等结果", "能办的都办过了。对方有回音，或者平台、法院来消息了，记下来再看下一步", listOf(StepButton.AddReply, StepButton.Solved))
        is NextStep.Nothing -> StepText(matter.outcome?.outcome?.label ?: "暂时没有要做的", matter.outcome?.note, emptyList())
    }

/** 以后可能拿不到的材料，趁现在存下。和「下一步」并排放，不挡着办事。 */
fun Assessment.saveSoonText(): StepText? =
    saveSoon?.let { gap ->
        StepText(
            "趁早存下「${gap.slot.title}」",
            "${gap.because}。${gap.slot.how}",
            listOf(StepButton.AddEvidence(gap.element.id, gap.slot.id), StepButton.SkipEvidence(gap.element.id, gap.slot.id)),
        )
    }

private fun Assessment.answer(step: NextStep.AnswerReply): StepText {
    val suggested = step.guide?.suggest?.let(playbook::option) ?: best?.option
    return StepText(
        step.guide?.meaning ?: "${other}回话了：${step.reply.act.label}",
        step.guide?.advice,
        listOfNotNull(suggested?.let { StepButton.OpenOption(it.id, it.title) }, StepButton.Solved),
    )
}

private fun doing(kind: ActionKind): String =
    when (kind) {
        ActionKind.HOLD -> "看看怎么做"
        ActionKind.KEEP -> "看看存什么"
        ActionKind.MESSAGE -> "看看怎么说"
        ActionKind.DOCUMENT -> "看看怎么写"
        ActionKind.CALL -> "看看怎么打"
        ActionKind.OPEN, ActionKind.VISIT -> "看看怎么办"
        ActionKind.REVIEW -> "看看怎么交"
    }

/** 离得近的日子说「今天」「明天」，远的写月日和星期。 */
fun shortDay(day: Day, today: Day): String =
    when (ChronoUnit.DAYS.between(today, day)) {
        -1L -> "昨天"
        0L -> "今天"
        1L -> "明天"
        else -> if (abs(ChronoUnit.DAYS.between(today, day)) <= 7) "${monthDay(day, today)}（${weekday(day)}）" else monthDay(day, today)
    }

/** 接在「到」后面的日子，数字开头的空一格。 */
private fun Assessment.after(day: Day): String = shortDay(day, today).let { if (it.first().isDigit()) " $it" else it }

/** 今年的不写年份。 */
fun monthDay(day: Day, today: Day): String = if (day.year == today.year) "${day.monthValue} 月 ${day.dayOfMonth} 日" else "${day.year} 年 ${day.monthValue} 月 ${day.dayOfMonth} 日"

fun weekday(day: Day): String = day.dayOfWeek.getDisplayName(TextStyle.SHORT, Locale.SIMPLIFIED_CHINESE)

/** 离期限还有多久。远的只说大概，说「还有 1096 天」没人算得清。 */
fun remaining(days: Int): String =
    when {
        days < 0 -> "过了 ${-days} 天"
        days <= 60 -> "还有 $days 天"
        days < 700 -> "还有约 ${days / 30} 个月"
        else -> "还有约 ${days / 365} 年"
    }

/** 列表里一眼能看出办到哪了。 */
fun Assessment.progressText(): String =
    when (matter.phase) {
        Phase.LOOKED -> matter.finding?.verdict?.label ?: matter.phase.label
        Phase.CLOSED -> matter.outcome?.outcome?.label ?: matter.phase.label
        Phase.WORKING ->
            when (val step = next) {
                is NextStep.WaitForReply -> "等到${after(step.until)}"
                is NextStep.WaitForResult -> "等结果"
                is NextStep.MindDeadline -> "还剩 ${step.deadline.daysLeft} 天"
                else -> "要处理"
            }
    }

/** 需要用户现在做点什么，还是只要等。 */
val Assessment.needsYou: Boolean
    get() =
        when (next) {
            is NextStep.ChooseSituation, is NextStep.WaitForReply, is NextStep.WaitForResult, is NextStep.Nothing -> false
            else -> matter.snoozedUntil?.let { it <= today } ?: true
        }

/** 首页、小组件上排在最前面的一件：先看要处理的，期限近的更靠前。 */
fun List<Assessment>.mostUrgent(): Assessment? =
    filter { it.matter.phase == Phase.WORKING }
        .minWithOrNull(compareBy<Assessment>({ !it.needsYou }, { one -> one.deadlines.firstOrNull { !it.met && it.daysLeft >= 0 }?.daysLeft ?: Int.MAX_VALUE }).thenByDescending { it.matter.updatedAt })
