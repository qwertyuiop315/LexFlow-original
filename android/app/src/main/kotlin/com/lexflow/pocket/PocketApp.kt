package com.lexflow.pocket

import android.app.Application
import android.content.ComponentCallbacks2
import android.content.Context
import com.lexflow.pocket.entry.DirectShare
import com.lexflow.pocket.entry.NextStepWidget
import com.lexflow.pocket.entry.ScreenshotWatch
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

open class PocketApp : Application() {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    open val graph: Graph by lazy { Graph(this) }

    /** 组装要读完法规库、开密钥，要几百毫秒。界面先画出来，再在这里等，不让主线程干等。 */
    suspend fun ready(): Graph = withContext(Dispatchers.Default) { graph }

    override fun onCreate() {
        super.onCreate()
        scope.launch {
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
