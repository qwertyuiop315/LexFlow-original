package com.lexflow.pocket.ui.home

import android.app.StatusBarManager
import android.content.ComponentName
import android.content.Context
import android.graphics.drawable.Icon
import android.os.Build
import androidx.annotation.RequiresApi
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalContext
import com.lexflow.pocket.R
import com.lexflow.pocket.entry.CheckTile
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.SecondaryButton

/** 把「看看这个」加进下拉快捷开关。系统会自己再问一遍；老系统没有这个接口，要用户手动拖。 */
@Composable
fun AddTileButton() {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
        val context = LocalContext.current
        SecondaryButton("把「看看这个」加进快捷开关", icon = R.drawable.ic_add) { context.addTile() }
    } else {
        Hint("在下拉快捷开关里点编辑，把「看看这个」拖上去")
    }
}

@RequiresApi(Build.VERSION_CODES.TIRAMISU)
private fun Context.addTile() =
    checkNotNull(getSystemService(StatusBarManager::class.java)).requestAddTileService(
        ComponentName(this, CheckTile::class.java),
        getString(R.string.tile_label),
        Icon.createWithResource(this, R.drawable.ic_tile),
        mainExecutor,
    ) { }
