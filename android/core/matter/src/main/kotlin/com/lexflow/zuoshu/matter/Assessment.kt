package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.knowledge.Question
import com.lexflow.zuoshu.knowledge.ReplyGuide
import com.lexflow.zuoshu.model.Certainty
import com.lexflow.zuoshu.model.Day

/** 现在最该做的一件事。首页卡片、通知和小组件显示的都是它。 */
sealed interface NextStep {
    /** 等到约定那天。 */
    data class WaitForDue(val due: Day) : NextStep

    /** 对方没说哪天，先要一个准日子。 */
    data object AskForDate : NextStep

    /** 到期了，问用户兑现了没有。 */
    data class AskOutcome(val due: Day) : NextStep

    /** 对方有了新回复，先看怎么应对。 */
    data class AnswerReply(val reply: Reply, val guide: ReplyGuide?) : NextStep

    /** 已经办了一步，等对方或者等结果到某天。 */
    data class WaitForReply(val until: Day, val action: MatterEvent.ActionTaken) : NextStep

    /** 有个期限快到了。 */
    data class MindDeadline(val deadline: Deadline) : NextStep

    /** 回答一个会影响办法选择的问题。 */
    data class Answer(val question: Question) : NextStep

    /** 按推荐的办法做。 */
    data class Act(val choice: RankedOption) : NextStep

    /** 能办的都办了，先等结果。 */
    data object WaitForResult : NextStep

    data object Nothing : NextStep
}

/** 对一件事的完整判断。每次有新记录都重算一遍。 */
class Assessment(val playbook: Playbook, val matter: Matter, val today: Day) {
    val situation = Situation(playbook, matter, today)
    val board: EvidenceBoard get() = situation.board
    val deadlines: List<Deadline> get() = situation.deadlines
    val ranked: List<RankedOption> = Planner.rank(playbook, situation)

    /** 眼下最合适的办法。没有一个合适时为空：该等结果就等，不硬推一个。 */
    val best: RankedOption? get() = ranked.firstOrNull()?.takeIf { it.score > 0 }
    val next: NextStep by lazy(::decide)

    /** 有份要紧的材料以后可能拿不到了，提醒用户趁早存下。它不挡着「下一步」。 */
    val saveSoon: Gap?
        get() {
            if (matter.outcome != null) return null
            return board.gaps.firstOrNull { it.slot.perishable != null && it.element.weight >= 2 && (it.element.id to it.slot.id) !in matter.skipped }
        }

    /** 还没回答、又会改变办法排序的问题。 */
    val openQuestions: List<Question> get() = playbook.questions.filter { it.id !in matter.answers }

    private fun decide(): NextStep {
        val due = matter.due
        val urgent = deadlines.firstOrNull { !it.met && it.daysLeft in 0..URGENT_DAYS }
        return when (matter.phase(today)) {
            Phase.CLOSED -> NextStep.Nothing
            Phase.NO_DATE -> NextStep.AskForDate
            Phase.WAITING -> NextStep.WaitForDue(checkNotNull(due))
            Phase.DUE_TODAY, Phase.OVERDUE -> NextStep.AskOutcome(checkNotNull(due))
            Phase.WORKING -> urgent?.let(NextStep::MindDeadline) ?: whileWorking()
        }
    }

    private fun whileWorking(): NextStep {
        val reply = matter.unansweredReply
        val waiting = matter.pending?.takeIf { reply == null }
        val until = waiting?.waitUntil?.takeIf { it > today }
        val question = openQuestions.firstOrNull().takeIf { matter.actions.isNotEmpty() || board.ready >= HALF }
        return when {
            reply != null -> NextStep.AnswerReply(reply, playbook.replies.find { it.act == reply.act })
            waiting != null && until != null -> NextStep.WaitForReply(until, waiting)
            question != null -> NextStep.Answer(question)
            else -> best?.let(NextStep::Act) ?: NextStep.WaitForResult
        }
    }

    /** 日期是推算的，要请用户确认一下。 */
    val dueIsGuess: Boolean get() = matter.promise?.certainty == Certainty.APPROXIMATE

    private companion object {
        const val URGENT_DAYS = 30
        const val HALF = 0.5
    }
}

/** 新情况带来的一处变化。 */
data class Change(val title: String, val because: String)

/** 比较前后两次判断，告诉用户「因为这件事，哪些地方跟着变了」。 */
object Impact {
    fun between(before: Assessment, after: Assessment): List<Change> =
        listOfNotNull(due(before, after), amount(before, after), option(before, after), deadline(before, after), evidence(before, after)) +
            staleDrafts(before, after)

    private fun due(before: Assessment, after: Assessment): Change? {
        val from = before.matter.due
        val to = after.matter.due?.takeIf { it != from } ?: return null
        val phrase = after.matter.promise?.duePhrase?.let { "对方说「$it」" } ?: "约定的日子变了"
        return Change(if (from == null) "兑现日定为 ${readable(to)}" else "兑现日从 ${readable(from)} 改为 ${readable(to)}", phrase)
    }

    private fun amount(before: Assessment, after: Assessment): Change? {
        val from = before.matter.outstanding ?: return null
        val to = after.matter.outstanding?.takeIf { it != from } ?: return null
        return Change("还差的钱从 $from 变成 $to", "已经收到 ${after.matter.received}")
    }

    private fun option(before: Assessment, after: Assessment): Change? {
        val from = before.best?.option ?: return null
        val to = after.best?.takeIf { it.option.id != from.id && after.matter.pursuing } ?: return null
        val known = before.ranked.find { it.option.id == to.option.id }?.reasons.orEmpty().map { it.text }
        val reason = to.support.firstOrNull { it.text !in known } ?: to.support.firstOrNull()
        val against = after.ranked.find { it.option.id == from.id }?.against?.firstOrNull { it.text !in before.best?.reasons.orEmpty().map { r -> r.text } }
        return Change("推荐的办法从「${from.title}」换成「${to.option.title}」", listOfNotNull(against?.text, reason?.text).joinToString("；"))
    }

    private fun deadline(before: Assessment, after: Assessment): Change? {
        val moved = after.deadlines.firstOrNull { now -> before.deadlines.any { it.limit.id == now.limit.id && it.endsOn != now.endsOn } } ?: return null
        return Change("${moved.limit.title}变为 ${readable(moved.endsOn)}", moved.because)
    }

    private fun evidence(before: Assessment, after: Assessment): Change? {
        val solved = before.board.missing - after.board.missing
        val title = solved.firstNotNullOfOrNull { after.playbook.element(it)?.title } ?: return null
        return Change("「$title」有材料支撑了", "证据齐全程度 ${percent(before.board.ready)} → ${percent(after.board.ready)}")
    }

    private fun staleDrafts(before: Assessment, after: Assessment): List<Change> =
        after.matter.drafts.filter { draft -> before.matter.drafts.any { it.id == draft.id } }.mapNotNull { draft ->
            val outdated = Drafting.outdatedFacts(draft, after.matter)
            if (outdated.isEmpty()) null else Change("《${draft.title}》需要更新", outdated.joinToString("；"))
        }

    private fun percent(value: Double) = "${(value * 100).toInt()}%"
}
