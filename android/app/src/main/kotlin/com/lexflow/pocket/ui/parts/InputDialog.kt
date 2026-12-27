package com.lexflow.pocket.ui.parts

import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import com.lexflow.pocket.ui.theme.Look

/** 要打字的弹窗。宽度不用系统默认的：用默认的，光标一闪就要把整个弹窗重排一遍，测试里会停不下来。 */
@Composable
fun InputDialog(title: String, action: String, ready: Boolean, onDismiss: () -> Unit, onDone: () -> Unit, content: @Composable () -> Unit) =
    AlertDialog(
        onDismissRequest = onDismiss,
        modifier = Modifier.padding(horizontal = 28.dp),
        properties = DialogProperties(usePlatformDefaultWidth = false),
        containerColor = Look.colors.card,
        title = { Text(title, style = Look.text.titleLarge) },
        text = content,
        confirmButton = { PrimaryButton(action, enabled = ready, onClick = onDone) },
        dismissButton = { PlainButton("取消", color = Look.colors.inkSoft, onClick = onDismiss) },
    )
