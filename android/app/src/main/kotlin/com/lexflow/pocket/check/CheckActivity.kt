package com.lexflow.pocket.capture

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.lexflow.pocket.MainActivity
import com.lexflow.pocket.entry.DirectShare
import com.lexflow.pocket.graph
import com.lexflow.pocket.ui.capture.CaptureActions
import com.lexflow.pocket.ui.capture.CaptureScreen
import com.lexflow.pocket.ui.theme.PocketTheme

/** 分享进来时打开的浮层。背后的聊天还看得见，处理完就回到原来的地方。 */
class CaptureActivity : ComponentActivity() {
    private val model: CaptureViewModel by viewModels { viewModelFactory { initializer { CaptureViewModel(graph) } } }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val incoming = Incoming.from(this)
        model.start(incoming)
        incoming.matter?.let { DirectShare.used(this, it) }
        val actions =
            CaptureActions(
                close = ::finish,
                iAm = model::iAm,
                edit = model::edit,
                attachTo = model::attachTo,
                classify = model::classify,
                save = model::save,
                open = { matter ->
                    startActivity(MainActivity.open(this, matter))
                    finish()
                },
            )
        setContent {
            val state by model.state.collectAsStateWithLifecycle()
            PocketTheme { CaptureScreen(state, model.pack.playbooks, model.today, actions) }
        }
    }
}
