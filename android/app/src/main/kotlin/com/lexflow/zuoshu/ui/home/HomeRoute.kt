package com.lexflow.zuoshu.ui.home

import android.Manifest
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickMultipleVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.ClipEntry
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.zuoshu.Graph
import com.lexflow.zuoshu.R
import com.lexflow.zuoshu.capture.CaptureActivity
import com.lexflow.zuoshu.capture.Incoming
import com.lexflow.zuoshu.matter.Assessment
import com.lexflow.zuoshu.ui.Frame
import com.lexflow.zuoshu.ui.Page
import com.lexflow.zuoshu.ui.matter.OutcomeDialog
import com.lexflow.zuoshu.ui.matter.StepRunner
import com.lexflow.zuoshu.ui.matter.StepTarget
import com.lexflow.zuoshu.ui.model
import com.lexflow.zuoshu.ui.parts.LinkRow
import com.lexflow.zuoshu.ui.theme.Look
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn

class HomeViewModel(graph: Graph) : ViewModel() {
    val steps = StepRunner(graph, viewModelScope)

    /** 还没读完存档时为空，避免先闪一下「没有记录」。 */
    val board: StateFlow<List<Assessment>?> = graph.desk.board.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
}

@Composable
fun HomeRoute(frame: Frame, pick: Boolean) {
    val context = LocalContext.current
    val model = model { HomeViewModel(frame.graph) }
    val board by model.board.collectAsStateWithLifecycle()
    var adding by rememberSaveable { mutableStateOf(false) }
    var picked by rememberSaveable { mutableStateOf(!pick) }
    val pictures = rememberLauncherForActivityResult(PickMultipleVisualMedia(MOST_PICTURES)) { uris -> if (uris.isNotEmpty()) context.capture(uris) }
    val choose = { pictures.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)) }
    LaunchedEffect(Unit) {
        if (!picked) {
            picked = true
            choose()
        }
    }
    board?.let { assessments ->
        AskToRemind(frame, assessments.isNotEmpty())
        HomeScreen(
            assessments,
            frame.graph.desk.today,
            HomeActions(
                open = { frame.go(Page.Matter(it)) },
                press = { assessment, button -> model.steps.press(assessment, button) { target -> if (target != StepTarget.Done) frame.go(Page.Matter(assessment.matter.id)) } },
                add = { adding = true },
                laws = { frame.go(Page.Law) },
                trust = { frame.go(Page.Trust) },
            ),
        )
    }
    val settling by model.steps.settling.collectAsStateWithLifecycle()
    settling?.let { OutcomeDialog(it, model.steps) }
    if (adding) {
        AddSheet(
            onDismiss = { adding = false },
            onPictures = {
                adding = false
                choose()
            },
        )
    }
}

private const val MOST_PICTURES = 12

/** 选好的图交给留底页处理，和从微信分享进来走同一条路。 */
internal fun Context.capture(pictures: List<Uri> = emptyList(), words: String? = null, matter: String? = null) {
    val intent = Intent(this, CaptureActivity::class.java)
    when {
        pictures.size > 1 -> intent.setAction(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(pictures))
        pictures.isNotEmpty() -> intent.setData(pictures.single())
        words != null -> intent.setAction(Intent.ACTION_SEND).putExtra(Intent.EXTRA_TEXT, words)
    }
    matter?.let { intent.putExtra(Incoming.EXTRA_MATTER, it) }
    startActivity(intent)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun AddSheet(matter: String? = null, onDismiss: () -> Unit, onPictures: () -> Unit) {
    val context = LocalContext.current
    val clipboard = LocalClipboard.current
    var paste by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(paste) {
        if (paste) {
            val words = clipboard.getClipEntry()?.words(context)
            context.capture(words = words.orEmpty(), matter = matter)
            onDismiss()
        }
    }
    ModalBottomSheet(onDismiss, containerColor = Look.colors.background) {
        Column(Modifier.padding(start = 20.dp, end = 20.dp, bottom = 24.dp), Arrangement.spacedBy(10.dp)) {
            Text(if (matter == null) "从哪里来？" else "对方怎么说的？", style = Look.text.titleLarge)
            LinkRow(R.drawable.ic_image, "选截图", "可以一次选几张连着的", onClick = onPictures)
            LinkRow(R.drawable.ic_paste, "粘贴聊天文字", "先在聊天里复制，再点这里") { paste = true }
            if (matter == null) {
                LinkRow(R.drawable.ic_pen, "自己写一条", "当面或电话里答应的事") {
                    onDismiss()
                    context.capture()
                }
            }
        }
    }
}

private fun ClipEntry.words(context: Context): String? = clipData.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(context)?.toString()

/** 留了第一条底之后再申请通知权限，这时用户知道通知是用来做什么的。 */
@Composable
private fun AskToRemind(frame: Frame, hasMatters: Boolean) {
    var asked by rememberSaveable { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(RequestPermission()) {}
    LaunchedEffect(hasMatters) {
        if (hasMatters && !asked && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !frame.graph.notifier.allowed) {
            asked = true
            ask.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
}
