package com.lexflow.pocket.ui.draft

import android.content.ActivityNotFoundException
import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.Graph
import com.lexflow.pocket.R
import com.lexflow.pocket.matter.Approval
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.matter.Issue
import com.lexflow.pocket.matter.Preview
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.parts.Glyph
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.theme.Look
import kotlinx.coroutines.launch

/** 打开系统界面类的动作：发送、拨号、打开网站、写日历。用户确认后才会打开。 */
@Composable
fun GateSheet(frame: Frame, action: ExternalAction, issues: List<Issue> = emptyList(), onDismiss: () -> Unit, onOpened: () -> Unit) {
    val scope = rememberCoroutineScope()
    GateSheet(frame.graph, action, issues, onDismiss, onFailed = { scope.launch { frame.messages.showSnackbar(it) } }, onOpened)
}

/** 送检浮层没有自己的导航，直接用这一个。 */
@Composable
fun GateSheet(graph: Graph, action: ExternalAction, issues: List<Issue> = emptyList(), onDismiss: () -> Unit, onFailed: (String) -> Unit, onOpened: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    ConfirmSheet(graph, action, issues, onDismiss) { approval ->
        scope.launch {
            val intent = graph.actions.open(approval)
            try {
                intent?.let(context::startActivity)
                onOpened()
            } catch (_: ActivityNotFoundException) {
                onDismiss()
                onFailed("手机上没有能打开它的应用")
            }
        }
    }
}

/**
 * 确认页。内容原样展示：看到什么，发出去的就是什么。
 *
 * [onApprove] 拿到的凭证五分钟内有效、只能用一次，没有它任何对外动作都执行不了。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConfirmSheet(graph: Graph, action: ExternalAction, issues: List<Issue> = emptyList(), onDismiss: () -> Unit, onApprove: (Approval) -> Unit) {
    val preview = remember(action, issues) { graph.gate.preview(action, issues) }
    ModalBottomSheet(onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = Look.colors.background) {
        ConfirmContent(preview, onDismiss) { graph.gate.approve(preview)?.let(onApprove) }
    }
}

@Composable
fun ConfirmContent(preview: Preview, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    val action = preview.action
    Column(Modifier.padding(start = 20.dp, end = 20.dp, bottom = 20.dp), Arrangement.spacedBy(14.dp)) {
        Text(question(action), style = Look.text.headlineSmall)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Glyph(R.drawable.ic_share, tint = Look.colors.inkSoft, size = 18.dp)
            Text(action.destination, color = Look.colors.inkSoft, style = Look.text.titleSmall)
        }
        val picture = remember(action) { (action as? ExternalAction.ShareFiles)?.files?.singleOrNull { it.endsWith(".png") }?.let { BitmapFactory.decodeFile(it)?.asImageBitmap() } }
        picture?.let { Image(it, "要发出去的图", Modifier.weight(2f, fill = false).fillMaxWidth().clip(Look.shapes.medium).background(Look.colors.sunk), contentScale = ContentScale.Fit) }
        Text(
            action.content,
            Modifier.weight(1f, fill = false).fillMaxWidth().background(Look.colors.sunk, Look.shapes.medium).verticalScroll(rememberScrollState()).padding(16.dp),
            style = Look.text.bodyLarge,
        )
        preview.blockers.forEach { Notice(it, blocking = true) }
        preview.warnings.forEach { Notice(it, blocking = false) }
        Hint(promise(action))
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            PlainButton("再想想", color = Look.colors.inkSoft, onClick = onDismiss)
            PrimaryButton(confirm(action), Modifier.weight(1f), preview.blockers.isEmpty(), onClick = onConfirm)
        }
    }
}

@Composable
internal fun Notice(text: String, blocking: Boolean) {
    val tone = if (blocking) Look.colors.urgent else Look.colors.pending
    Text(
        if (blocking) "要先改掉：$text" else "请核对：$text",
        Modifier.fillMaxWidth().background(tone.soft, Look.shapes.small).padding(horizontal = 14.dp, vertical = 10.dp),
        color = tone.text,
        style = Look.text.bodyMedium,
    )
}

private fun question(action: ExternalAction): String =
    when (action) {
        is ExternalAction.SendText -> "就这样发出去？"
        is ExternalAction.ShareFiles -> "把这份文件发出去？"
        is ExternalAction.Dial -> "打这个电话？"
        is ExternalAction.OpenSite -> "打开这个网站？"
        is ExternalAction.AddToCalendar -> "记进手机日历？"
        is ExternalAction.HandOff -> "把这些内容交给工作台？"
        is ExternalAction.AskCloud -> "请云端帮忙改写？"
    }

private fun confirm(action: ExternalAction): String =
    when (action) {
        is ExternalAction.SendText, is ExternalAction.ShareFiles -> "确认，去选应用"
        is ExternalAction.Dial -> "确认，去拨号"
        is ExternalAction.OpenSite -> "确认，打开"
        is ExternalAction.AddToCalendar -> "确认，去日历"
        is ExternalAction.HandOff -> "确认，加密发送"
        is ExternalAction.AskCloud -> "确认，发给云端"
    }

/** 说清楚点了之后会发生什么、不会发生什么。 */
private fun promise(action: ExternalAction): String =
    when (action) {
        is ExternalAction.SendText, is ExternalAction.ShareFiles -> "接着会打开分享面板，由你选聊天对象、由你按发送。LexFlow 不会替你发。"
        is ExternalAction.Dial -> "接着会打开拨号界面，由你按拨出。"
        is ExternalAction.OpenSite -> "会用浏览器打开，LexFlow 不会替你填任何内容。"
        is ExternalAction.AddToCalendar -> "接着会打开日历，由你按保存。"
        is ExternalAction.HandOff ->
            "认得出的称呼、号码和地址已经换成代号；正文里提到的别人不一定认得全，请先看一遍。内容加密后才离开手机，中转时看不到。" + if (action.files.isEmpty()) "" else "原文件里的人脸和声音没有遮挡，对方复核时会在工作台上解开。"
        is ExternalAction.AskCloud -> "认得出的称呼、号码和地址已经换成代号；正文里提到的别人不一定认得全，请先看一遍。改写回来的稿子要你看过才会用。"
    }
