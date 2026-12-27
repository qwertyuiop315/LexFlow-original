package com.lexflow.pocket

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.lifecycleScope
import com.lexflow.pocket.capture.Incoming
import com.lexflow.pocket.ui.PocketNavigation
import com.lexflow.pocket.ui.theme.PocketTheme
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/** 从外面打开应用时要去的地方。 */
sealed interface Entry {
    data class OpenMatter(val matter: String, val notKept: Boolean) : Entry

    data class Pair(val code: String) : Entry

    data object PickPictures : Entry
}

class MainActivity : ComponentActivity() {
    private val entry = MutableStateFlow<Entry?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) entry.value = entryOf(intent)
        setContent { PocketTheme { PocketNavigation(graph, entry) } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        entry.value = entryOf(intent)
    }

    override fun onResume() {
        super.onResume()
        graph.desk.refreshDay()
        lifecycleScope.launch { graph.reminders.fire() }
    }

    private fun entryOf(intent: Intent): Entry? {
        val matter = intent.getStringExtra(Incoming.EXTRA_MATTER)
        return when {
            matter != null -> Entry.OpenMatter(matter, notKept = intent.action == ACTION_NOT_KEPT)
            intent.action == ACTION_PICK -> Entry.PickPictures
            intent.action == Intent.ACTION_VIEW -> intent.dataString?.let(Entry::Pair)
            else -> null
        }
    }

    companion object {
        const val ACTION_OPEN = "com.lexflow.pocket.OPEN"
        const val ACTION_NOT_KEPT = "com.lexflow.pocket.NOT_KEPT"
        private const val ACTION_PICK = "com.lexflow.pocket.PICK"

        fun open(context: Context, matter: String): Intent =
            Intent(context, MainActivity::class.java).setAction(ACTION_OPEN).putExtra(Incoming.EXTRA_MATTER, matter).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

        fun pick(context: Context): Intent = Intent(context, MainActivity::class.java).setAction(ACTION_PICK).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
}
