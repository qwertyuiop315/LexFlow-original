package com.lexflow.pocket.matter

import com.lexflow.pocket.language.TextSimilarity
import com.lexflow.pocket.model.Timestamp
import com.lexflow.pocket.privacy.OutboundCheck
import java.time.Duration

/** 会影响到外面的动作：发消息、打电话、共享文件、联网。应用里没有别的途径做这些事。 */
sealed interface ExternalAction {
    /** 给用户看的、即将离开手机的全部内容。 */
    val content: String

    /** 去哪里。 */
    val destination: String

    data class SendText(override val content: String, override val destination: String) : ExternalAction

    data class ShareFiles(val files: List<String>, override val content: String, override val destination: String) : ExternalAction

    data class Dial(val number: String, override val destination: String) : ExternalAction {
        override val content: String get() = number
    }

    data class OpenSite(val url: String, override val destination: String) : ExternalAction {
        override val content: String get() = url
    }

    data class AddToCalendar(override val content: String, val on: java.time.LocalDate) : ExternalAction {
        override val destination: String get() = "手机日历"
    }

    /**
     * 加密移交给电脑上的工作台。[payload] 是真正要加密发出的数据，[content] 是同一份内容的可读版本；
     * [files] 是用户勾选了要一起交过去的原文件。
     */
    data class HandOff(override val content: String, val payload: String, override val destination: String, val files: List<String> = emptyList()) : ExternalAction

    /** 请云端大模型润色。只发脱敏后的文字。 */
    data class AskCloud(override val content: String, override val destination: String) : ExternalAction
}

/** 确认页要显示的内容。[blockers] 不解决就不能继续。 */
class Preview internal constructor(val action: ExternalAction, val warnings: List<String>, val blockers: List<String>) {
    val digest: String = sha256(listOf(action.destination, action.content, attached()).joinToString("\n").toByteArray())

    /** 一起发出去、但不在 [ExternalAction.content] 里的东西。 */
    private fun attached(): String =
        when (action) {
            is ExternalAction.HandOff -> action.payload + action.files
            is ExternalAction.ShareFiles -> action.files.toString()
            else -> ""
        }
}

/**
 * 用户点了确认之后才有的凭证。
 *
 * 构造函数不公开，只有 [ConfirmationGate] 能发；所有对外动作的执行接口都要求传入它。
 * 所以没有凭证，就调不动执行器，编译不过。绕开执行器自己发起分享、拨号、联网的，由应用里的 RulesTest 扫源码拦下。
 */
class Approval internal constructor(val action: ExternalAction, val digest: String, internal val grantedAt: Timestamp)

/** 确认闸门：先预览，再确认，凭证限时且只能用一次。 */
class ConfirmationGate(private val clock: () -> Timestamp) {
    private val spent = mutableSetOf<Approval>()

    /** 脱敏内容要出手机时，露出号码就拦下；普通消息里有号码只提醒，由用户决定。 */
    fun preview(action: ExternalAction, issues: List<Issue> = emptyList()): Preview {
        val exposed = OutboundCheck.exposed(listOfNotNull(action.content, (action as? ExternalAction.HandOff)?.payload))
        val mustBeMasked = action is ExternalAction.HandOff || action is ExternalAction.AskCloud
        val numbers = exposed.map { if (mustBeMasked) "还有没处理的$it，不能发出" else "内容里有$it，确定要发吗" }
        val (blocking, others) = issues.partition { it.severity == Severity.MUST_FIX }
        return Preview(
            action = action,
            warnings = others.map { it.message }.distinct() + if (mustBeMasked) emptyList() else numbers,
            blockers = blocking.map { it.message }.distinct() + if (mustBeMasked) numbers else emptyList(),
        )
    }

    /** 用户在确认页点了按钮。[shown] 是当时屏幕上显示的内容，和要执行的对不上就不发凭证。 */
    fun approve(preview: Preview, shown: String): Approval? {
        val same = TextSimilarity.normalized(shown) == TextSimilarity.normalized(preview.action.content)
        return if (preview.blockers.isEmpty() && same) Approval(preview.action, preview.digest, clock()) else null
    }

    /** 执行前核销凭证。过期或用过的返回空。 */
    @Synchronized
    fun redeem(approval: Approval): ExternalAction? {
        val fresh = Duration.between(approval.grantedAt, clock()) <= VALID_FOR
        return if (fresh && spent.add(approval)) approval.action else null
    }

    private companion object {
        val VALID_FOR: Duration = Duration.ofMinutes(5)
    }
}
