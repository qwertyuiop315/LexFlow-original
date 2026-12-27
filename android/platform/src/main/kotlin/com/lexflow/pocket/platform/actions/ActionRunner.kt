package com.lexflow.pocket.platform.actions

import android.content.Context
import android.content.Intent
import android.content.IntentSender
import android.net.Uri
import android.provider.CalendarContract
import androidx.core.content.FileProvider
import androidx.core.net.toUri
import com.lexflow.pocket.matter.Approval
import com.lexflow.pocket.matter.ConfirmationGate
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.platform.storage.OutboundLedger
import java.io.File
import java.time.ZoneId

/**
 * 执行用户确认过的对外动作。
 *
 * 整个应用只有这里会把内容交到外面，而且必须拿着确认凭证来。
 * 每次执行都先记进对外账本，再动手。
 */
class ActionRunner(
    private val context: Context,
    private val gate: ConfirmationGate,
    private val ledger: OutboundLedger,
    /** 用户在分享面板里选了哪个应用，通过它得知。 */
    private val onChosen: IntentSender? = null,
) {
    /** 返回要打开的系统界面。凭证过期或用过时返回空，需要重新确认。 */
    suspend fun open(approval: Approval): Intent? = perform(approval, ::intent)

    /** 需要联网的动作：核销凭证、记账之后才执行 [block]。 */
    suspend fun <T> perform(approval: Approval, block: suspend (ExternalAction) -> T): T? {
        val action = gate.redeem(approval) ?: return null
        ledger.record(label(action), action.destination, action.content, approval.digest)
        return block(action)
    }

    private suspend fun intent(action: ExternalAction): Intent =
        when (action) {
            is ExternalAction.SendText -> chooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, action.content), action)
            is ExternalAction.ShareFiles -> chooser(shareFiles(action), action)
            // 只打开拨号界面，要不要拨出去由用户按。
            is ExternalAction.Dial -> Intent(Intent.ACTION_DIAL, "tel:${action.number}".toUri())
            is ExternalAction.OpenSite -> Intent(Intent.ACTION_VIEW, action.url.toUri().also { require(it.scheme in WEB) { "只打开网址" } })
            is ExternalAction.AddToCalendar -> calendar(action)
            is ExternalAction.HandOff, is ExternalAction.AskCloud -> error("联网动作要用 perform")
        }

    private fun chooser(intent: Intent, action: ExternalAction): Intent = Intent.createChooser(intent, action.destination, onChosen)

    private fun shareFiles(action: ExternalAction.ShareFiles): Intent {
        val uris: List<Uri> = action.files.map { FileProvider.getUriForFile(context, "${context.packageName}.files", File(it)) }
        // 只有一个文件时按单个分享，写明类型。不少聊天应用只接这一种。
        val intent =
            if (uris.size == 1) {
                Intent(Intent.ACTION_SEND).setType(context.contentResolver.getType(uris.single())).putExtra(Intent.EXTRA_STREAM, uris.single())
            } else {
                Intent(Intent.ACTION_SEND_MULTIPLE).setType("*/*").putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(uris))
            }
        return intent
            .putExtra(Intent.EXTRA_TEXT, action.content)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }

    private fun calendar(action: ExternalAction.AddToCalendar): Intent {
        val begin = action.on.atTime(REMIND_HOUR, 0).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
        return Intent(Intent.ACTION_INSERT, CalendarContract.Events.CONTENT_URI)
            .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, begin)
            .putExtra(CalendarContract.Events.TITLE, action.content)
    }

    companion object {
        private const val REMIND_HOUR = 10

        /** 交给浏览器打开。法院的在线服务网站登记的是没加密的地址，不能只认 https。 */
        private val WEB = setOf("https", "http")

        /** 账本里显示的动作名称。 */
        fun label(action: ExternalAction): String =
            when (action) {
                is ExternalAction.SendText -> "发送文字"
                is ExternalAction.ShareFiles -> "分享文件"
                is ExternalAction.Dial -> "打电话"
                is ExternalAction.OpenSite -> "打开网站"
                is ExternalAction.AddToCalendar -> "写入日历"
                is ExternalAction.HandOff -> "交给工作台"
                is ExternalAction.AskCloud -> "请云端润色"
            }
    }
}
