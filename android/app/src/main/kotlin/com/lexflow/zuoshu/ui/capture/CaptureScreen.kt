package com.lexflow.zuoshu.ui.capture

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.lexflow.zuoshu.R
import com.lexflow.zuoshu.capture.CaptureForm
import com.lexflow.zuoshu.capture.CaptureState
import com.lexflow.zuoshu.desk.shortDay
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.matter.Matter
import com.lexflow.zuoshu.model.Day
import com.lexflow.zuoshu.ui.matter.ChangeList
import com.lexflow.zuoshu.ui.parts.Choices
import com.lexflow.zuoshu.ui.parts.Glyph
import com.lexflow.zuoshu.ui.parts.GlyphButton
import com.lexflow.zuoshu.ui.parts.Hint
import com.lexflow.zuoshu.ui.parts.PrimaryButton
import com.lexflow.zuoshu.ui.parts.SecondaryButton
import com.lexflow.zuoshu.ui.theme.Look

class CaptureActions(
    val close: () -> Unit,
    val iAm: (String) -> Unit,
    val edit: (CaptureForm) -> Unit,
    val attachTo: (Matter?) -> Unit,
    val classify: (Playbook) -> Unit,
    val save: () -> Unit,
    val open: (matter: String) -> Unit,
)

/** 留底浮层。上面留出一截，能看到原来的聊天。 */
@Composable
fun CaptureScreen(state: CaptureState, playbooks: List<Playbook>, today: Day, actions: CaptureActions) {
    Box(
        Modifier
            .fillMaxSize()
            .background(Color.Black.copy(alpha = 0.32f))
            .clickable(remember { MutableInteractionSource() }, indication = null, onClickLabel = "关闭", onClick = actions.close),
        Alignment.BottomCenter,
    ) {
        Surface(
            // 吃掉点击，免得点到面板空白处也关掉。
            Modifier.clickable(remember { MutableInteractionSource() }, indication = null, onClick = {}).fillMaxWidth().widthIn(max = 640.dp),
            RoundedCornerShape(topStart = 26.dp, topEnd = 26.dp),
            Look.colors.background,
        ) {
            Column(Modifier.heightIn(max = maxSheetHeight()).navigationBarsPadding().imePadding()) {
                SheetHeader(actions.close)
                when (state) {
                    is CaptureState.Reading -> ReadingView(state)
                    is CaptureState.WhoAmI -> WhoAmIView(state.names, actions.iAm)
                    is CaptureState.Review -> ReviewView(state, playbooks, today, actions)
                    is CaptureState.Saved -> SavedView(state, today, actions)
                    is CaptureState.Failed -> FailedView(state.message, actions.close)
                }
            }
        }
    }
}

@Composable
private fun maxSheetHeight() = with(LocalDensity.current) { (LocalWindowInfo.current.containerSize.height * 0.9f).toDp() }

@Composable
private fun SheetHeader(onClose: () -> Unit) =
    Row(Modifier.fillMaxWidth().padding(start = 20.dp, top = 14.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("留个底", style = Look.text.headlineSmall)
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                Glyph(R.drawable.ic_shield, tint = Look.colors.confirmed.strong, size = 15.dp)
                Hint("在手机上识别，没有联网")
            }
        }
        GlyphButton(R.drawable.ic_close, "关闭", onClick = onClose)
    }

@Composable
private fun ReadingView(state: CaptureState.Reading) {
    val text = if (state.total > 1) "正在认字，第 ${(state.done + 1).coerceAtMost(state.total)} 张，共 ${state.total} 张" else "正在认字"
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 36.dp).semantics { liveRegion = LiveRegionMode.Polite },
        Arrangement.spacedBy(14.dp),
    ) {
        Text(text, style = Look.text.titleMedium)
        LinearProgressIndicator(Modifier.fillMaxWidth().semantics { contentDescription = text }, Look.colors.confirmed.strong, Look.colors.confirmed.soft)
        Hint("接着会找出谁答应了什么、多少钱、哪天之前")
    }
}

@Composable
private fun WhoAmIView(names: List<String>, onChoose: (String) -> Unit) =
    Column(Modifier.padding(20.dp), Arrangement.spacedBy(14.dp)) {
        Text("聊天里哪个是你？", style = Look.text.titleLarge)
        Hint("选一次就会记住，只存在这台手机上")
        Choices(names, null, { it }, onSelect = onChoose)
    }

@Composable
private fun SavedView(state: CaptureState.Saved, today: Day, actions: CaptureActions) =
    Column(Modifier.verticalScroll(rememberScrollState()).padding(20.dp).semantics { liveRegion = LiveRegionMode.Polite }, Arrangement.spacedBy(14.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.background(Look.colors.confirmed.soft, RoundedCornerShape(50)).padding(10.dp)) { Glyph(R.drawable.ic_check, tint = Look.colors.confirmed.strong) }
            Column {
                Text("「${state.title}」记下了", style = Look.text.titleLarge)
                Hint(state.remindOn?.let { "${shortDay(it, today)}上午 10 点提醒你问一声" } ?: "随时可以打开看下一步怎么办")
            }
        }
        if (state.changes.isNotEmpty()) {
            Text("因为这次的新情况，这些跟着变了", style = Look.text.titleSmall)
            ChangeList(state.changes)
        }
        val look = @Composable { modifier: Modifier -> PrimaryButton(if (state.followed) "看看怎么办" else "看看这件事", modifier) { actions.open(state.matter) } }
        val back = @Composable { modifier: Modifier -> SecondaryButton("回到聊天", modifier, onClick = actions.close) }
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp)) {
            back(Modifier.weight(1f))
            look(Modifier.weight(1f))
        }
    }

@Composable
private fun FailedView(message: String, onClose: () -> Unit) =
    Column(Modifier.fillMaxWidth().padding(20.dp), Arrangement.spacedBy(14.dp)) {
        Text(message, style = Look.text.titleMedium)
        Hint("可以换一张更清楚的截图，或者复制聊天文字再分享进来")
        PrimaryButton("知道了", Modifier.fillMaxWidth(), onClick = onClose)
    }
