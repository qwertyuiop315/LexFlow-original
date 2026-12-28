package com.lexflow.pocket.check

import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.lexflow.pocket.MainActivity
import com.lexflow.pocket.entry.DirectShare
import com.lexflow.pocket.graph
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.model.PloySign
import com.lexflow.pocket.platform.actions.ResultCard
import com.lexflow.pocket.pocket
import com.lexflow.pocket.ui.check.CheckActions
import com.lexflow.pocket.ui.check.CheckScreen
import com.lexflow.pocket.ui.draft.GateSheet
import com.lexflow.pocket.ui.theme.PocketTheme

/** 内容送进来时打开的浮层。背后的应用还看得见，处理完就回到原来的地方。 */
class CheckActivity : ComponentActivity() {
    private val model: CheckViewModel by viewModels { viewModelFactory { initializer { CheckViewModel(pocket) } } }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val incoming = Incoming.from(this)
        model.start(incoming)
        incoming.matter?.let { DirectShare.used(this, it) }
        setContent { PocketTheme { Content() } }
    }

    @Composable
    private fun Content() {
        val view by model.view.collectAsStateWithLifecycle()
        var asking by remember { mutableStateOf<ExternalAction?>(null) }
        val locked by pocket.locked.collectAsStateWithLifecycle()
        // 数据钥匙打不开，什么都做不了，到主界面去说明。
        LaunchedEffect(locked) {
            if (locked) {
                startActivity(Intent(this@CheckActivity, MainActivity::class.java))
                finish()
            }
        }
        // 选了处境的直接去看分析；只是补了材料的，先让用户看看变了什么。
        LaunchedEffect(view.saved) { view.saved?.takeIf { it.openNow }?.let { open(it.matter) } }
        CheckScreen(
            view,
            { model.pack },
            CheckActions(
                close = ::finish,
                show = model::show,
                heard = model::heard,
                correct = model::correct,
                pursue = model::pursue,
                follow = model::follow,
                edit = model::edit,
                attach = model::attach,
                tell = { examined ->
                    val inspection = examined.inspection.run { copy(signs = signs + view.heard.map { PloySign(it, Keeper.HEARD) }) }
                    asking = ResultCard.share(graph.files, inspection, examined.sha256, examined.preview)
                },
                hotline = { asking = ExternalAction.Dial(HOTLINE, "反诈劝阻咨询专线") },
                open = ::open,
            ),
        )
        asking?.let { action -> GateSheet(graph, action, onDismiss = { asking = null }, onFailed = ::say) { asking = null } }
    }

    private fun open(matter: String) {
        startActivity(MainActivity.open(this, matter))
        finish()
    }

    private fun say(message: String) = Toast.makeText(this, message, Toast.LENGTH_LONG).show()

    private companion object {
        const val HOTLINE = "96110"
    }
}
