package com.lexflow.pocket.ui.parts

import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.lexflow.pocket.ui.theme.Look

/** 删之前再问一句。要先通知服务器时会等一会儿，这段时间写明正在删，不让再点。 */
@Composable
fun DeleteDialog(title: String, detail: String, action: String, onKeep: () -> Unit, onDelete: () -> Unit) {
    var deleting by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = { if (!deleting) onKeep() },
        containerColor = Look.colors.card,
        title = { Text(title, style = Look.text.titleLarge) },
        text = { Text(if (deleting) "正在删…" else detail, style = Look.text.bodyMedium) },
        confirmButton = {
            if (!deleting) {
                PlainButton(action, color = Look.colors.urgent.text) {
                    deleting = true
                    onDelete()
                }
            }
        },
        dismissButton = { if (!deleting) PlainButton("留着", onClick = onKeep) },
    )
}
