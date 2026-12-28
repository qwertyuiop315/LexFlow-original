package com.lexflow.pocket.ui.home

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.PocketApp
import com.lexflow.pocket.ui.parts.DeleteDialog
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.theme.Look
import kotlinx.coroutines.launch

/** 数据钥匙坏了或者没了，存着的内容打不开。说清楚原因，让用户自己决定再试还是清空，不替他删。 */
@Composable
fun LockedScreen(app: PocketApp) {
    var asking by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().background(Look.colors.background).safeDrawingPadding().padding(24.dp), Arrangement.spacedBy(16.dp, Alignment.CenterVertically)) {
        Text("以前存的内容打不开", style = Look.text.headlineMedium)
        Text("内容是加密存的，手机里的钥匙坏了或者丢了。可以先再试一次，或者重启手机后再打开。", color = Look.colors.inkSoft, style = Look.text.bodyLarge)
        Text("一直打不开的话，这些内容谁也解不开，只能清空，重新开始。聊天软件和相册里的原件不受影响。", color = Look.colors.inkSoft, style = Look.text.bodyLarge)
        PrimaryButton("再试一次", Modifier.fillMaxWidth()) { app.locked.value = false }
        SecondaryButton("清空，重新开始", Modifier.fillMaxWidth()) { asking = true }
    }
    if (asking) {
        DeleteDialog("清空，重新开始？", "所有事项、存下的材料和设置都会删掉，找不回来。", "清空", onKeep = { asking = false }) { app.scope.launch { app.startOver() } }
    }
}
