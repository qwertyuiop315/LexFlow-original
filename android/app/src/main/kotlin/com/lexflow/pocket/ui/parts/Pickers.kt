package com.lexflow.pocket.ui.parts

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.OpenMultipleDocuments
import androidx.activity.result.contract.ActivityResultContracts.PickMultipleVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.ClipEntry
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.check.CheckActivity
import com.lexflow.pocket.check.Incoming
import com.lexflow.pocket.check.Samples
import com.lexflow.pocket.ui.home.AddTileButton
import com.lexflow.pocket.ui.theme.Look
import kotlinx.coroutines.launch

/** 送检的几条路。选好的内容都交给送检浮层，和从别的应用分享进来走同一条路。 */
class Pickers(val media: () -> Unit, val sound: () -> Unit, val words: () -> Unit, val screen: () -> Unit, val sample: (Samples) -> Unit)

/** [matter] 和 [into] 说明是替哪件事、哪一格材料选的。 */
@Composable
fun rememberPickers(matter: String? = null, into: Pair<String, String>? = null): Pickers {
    val context = LocalContext.current
    var typing by rememberSaveable { mutableStateOf(false) }
    var explaining by rememberSaveable { mutableStateOf(false) }
    val current by rememberUpdatedState(matter to into)

    fun send(files: List<Uri> = emptyList(), words: String? = null) {
        if (files.isEmpty() && words == null) return
        val (which, slot) = current
        context.startActivity(Incoming.fill(Intent(context, CheckActivity::class.java), files.take(Incoming.MOST_FILES), words, which, slot))
    }
    val media = rememberLauncherForActivityResult(PickMultipleVisualMedia(Incoming.MOST_FILES)) { send(it) }
    val sound = rememberLauncherForActivityResult(OpenMultipleDocuments()) { send(it) }
    if (typing) {
        WordsDialog(onDismiss = { typing = false }) {
            typing = false
            send(words = it)
        }
    }
    if (explaining) ScreenSteps { explaining = false }
    return remember {
        Pickers(
            media = { media.launch(PickVisualMediaRequest(PickVisualMedia.ImageAndVideo)) },
            sound = { sound.launch(arrayOf("audio/*")) },
            words = { typing = true },
            screen = { explaining = true },
            sample = { context.startActivity(Intent(context, CheckActivity::class.java).putExtra(Incoming.EXTRA_SAMPLE, it.name)) },
        )
    }
}

/** 看屏幕要从别的应用上面开始：在这里直接取，拍到的只会是 LexFlow 自己。 */
@Composable
private fun ScreenSteps(onDismiss: () -> Unit) =
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Look.colors.card,
        title = { Text("看正在放的视频、直播", style = Look.text.titleLarge) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                listOf("打开那个视频或直播，让它放着", "从屏幕顶上往下拉，点「看看这个」", "系统会问要不要共享屏幕，同意以后看几秒就停").forEachIndexed { index, step ->
                    Text("${index + 1}. $step", style = Look.text.bodyLarge)
                }
                AddTileButton()
            }
        },
        confirmButton = { PlainButton("知道了", onClick = onDismiss) },
    )

/** 粘贴文字。剪贴板里有的先填上，用户看得到要送什么。 */
@Composable
private fun WordsDialog(onDismiss: () -> Unit, onSend: (String) -> Unit) {
    val context = LocalContext.current
    val clipboard = LocalClipboard.current
    var text by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(Unit) { if (text.isEmpty()) text = clipboard.getClipEntry()?.words(context).orEmpty() }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Look.colors.card,
        title = { Text("看哪段文字？", style = Look.text.titleLarge) },
        text = { Field(text, "文字、评论或者链接", hint = "剪贴板里有的已经填上了", singleLine = false) { text = it } },
        confirmButton = { PrimaryButton("看看", enabled = text.isNotBlank()) { onSend(text) } },
        dismissButton = { PlainButton("取消", color = Look.colors.inkSoft, onClick = onDismiss) },
    )
}

private fun ClipEntry.words(context: Context): String? = clipData.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(context)?.toString()

/** 底部弹出的一栏：从哪里选内容。 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PickSheet(title: String, pickers: Pickers, onDismiss: () -> Unit) {
    fun row(action: () -> Unit): () -> Unit = {
        onDismiss()
        action()
    }
    ModalBottomSheet(onDismiss, containerColor = Look.colors.background) {
        Column(Modifier.padding(start = 20.dp, end = 20.dp, bottom = 24.dp), Arrangement.spacedBy(10.dp)) {
            Text(title, style = Look.text.titleLarge)
            LinkRow(R.drawable.ic_image, "选截图、照片或视频", "可以一次选几份", onClick = row(pickers.media))
            LinkRow(R.drawable.ic_sound, "选录音", "语音消息要先在原来的应用里存成文件", onClick = row(pickers.sound))
            LinkRow(R.drawable.ic_paste, "粘贴或写一段文字", null, onClick = row(pickers.words))
        }
    }
}
