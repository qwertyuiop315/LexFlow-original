package com.lexflow.pocket

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import com.lexflow.pocket.check.Incoming
import com.lexflow.pocket.ui.PocketNavigation
import com.lexflow.pocket.ui.home.LockedScreen
import com.lexflow.pocket.ui.theme.PocketTheme
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/** 从外面打开应用时要去的地方。 */
sealed interface Entry {
    data class OpenMatter(val matter: String) : Entry

    data class Pair(val code: String) : Entry

    data object Pick : Entry
}

class MainActivity : ComponentActivity() {
    private val entry = MutableStateFlow<Entry?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) go(intent)
        setContent {
            PocketTheme {
                val locked by pocket.locked.collectAsStateWithLifecycle()
                if (locked) LockedScreen(pocket) else PocketNavigation(pocket, entry)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        go(intent)
    }

    /** 首页以外的页面都要用到存着的事和法规库，等它们读好再过去。 */
    private fun go(intent: Intent) {
        val target = entryOf(intent) ?: return
        lifecycleScope.launch {
            pocket.ready()
            entry.value = target
        }
    }

    override fun onResume() {
        super.onResume()
        lifecycleScope.launch {
            val graph = pocket.ready()
            graph.desk.refreshDay()
            graph.reminders.fire()
        }
    }

    private fun entryOf(intent: Intent): Entry? {
        val matter = intent.getStringExtra(Incoming.EXTRA_MATTER)
        return when {
            matter != null -> Entry.OpenMatter(matter)
            intent.action == ACTION_PICK -> Entry.Pick
            intent.action == Intent.ACTION_VIEW -> intent.dataString?.let(Entry::Pair)
            else -> null
        }
    }

    companion object {
        const val ACTION_OPEN = "com.lexflow.pocket.OPEN"
        private const val ACTION_PICK = "com.lexflow.pocket.PICK"

        fun open(context: Context, matter: String): Intent =
            Intent(context, MainActivity::class.java).setAction(ACTION_OPEN).putExtra(Incoming.EXTRA_MATTER, matter).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

        fun pick(context: Context): Intent = Intent(context, MainActivity::class.java).setAction(ACTION_PICK).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
}
