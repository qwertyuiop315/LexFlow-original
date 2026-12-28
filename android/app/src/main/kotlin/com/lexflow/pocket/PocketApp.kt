package com.lexflow.pocket

import android.app.Application
import android.content.ComponentCallbacks2
import android.content.Context
import com.lexflow.pocket.entry.DirectShare
import com.lexflow.pocket.entry.NextStepWidget
import com.lexflow.pocket.entry.ScreenshotWatch
import com.lexflow.pocket.platform.storage.DeviceKey
import com.lexflow.pocket.platform.storage.KeyLostException
import com.lexflow.pocket.platform.storage.KeySource
import com.lexflow.pocket.platform.storage.PocketDatabase
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

open class PocketApp : Application() {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    protected open val keys: KeySource by lazy { DeviceKey(this) }
    open val graph: Graph by lazy { Graph(this, keys = keys) }

    /** 数据钥匙打不开时为真，界面换成 [com.lexflow.pocket.ui.home.LockedScreen]。 */
    val locked = MutableStateFlow(false)

    /**
     * 组装要读完法规库、开密钥，要几百毫秒。界面先画出来，再在这里等，不让主线程干等。
     *
     * 钥匙打不开时一直等着，等用户决定再试一次，还是清空重来。
     */
    suspend fun ready(): Graph =
        withContext(Dispatchers.Default) {
            while (true) {
                try {
                    return@withContext graph
                } catch (_: KeyLostException) {
                    locked.value = true
                    locked.first { !it }
                }
            }
            error("走不到这里")
        }

    /** 没有钥匙，以前存的谁也解不开。用户确认以后删掉，换一把新钥匙重新开始。 */
    suspend fun startOver() =
        withContext(Dispatchers.IO) {
            PocketDatabase.destroy(this@PocketApp)
            Graph.evidence(this@PocketApp).deleteRecursively()
            keys.renew()
            locked.value = false
        }

    override fun onCreate() {
        super.onCreate()
        scope.launch {
            val graph = ready()
            graph.files.clearExposed()
            // 事情一有变化，提醒、桌面小组件和分享面板跟着更新。
            launch {
                graph.desk.board.collectLatest { board ->
                    graph.reminders.plan()
                    NextStepWidget.refresh(this@PocketApp)
                    DirectShare.publish(this@PocketApp, board)
                }
            }
            launch { graph.settings.settings.distinctUntilChangedBy { it.watchScreenshots }.collectLatest { ScreenshotWatch.set(this@PocketApp, it.watchScreenshots) } }
        }
    }

    /** 应用退到后台、系统要收回内存时，先放掉模型，下次用到再装。 */
    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level >= ComponentCallbacks2.TRIM_MEMORY_BACKGROUND) scope.launch { graph.reader.release() }
    }
}

val Context.pocket: PocketApp get() = applicationContext as PocketApp

val Context.graph: Graph get() = pocket.graph
