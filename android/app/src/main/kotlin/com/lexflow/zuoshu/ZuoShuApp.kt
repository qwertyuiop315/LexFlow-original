package com.lexflow.zuoshu

import android.app.Application
import android.content.ComponentCallbacks2
import android.content.Context
import com.lexflow.zuoshu.entry.DirectShare
import com.lexflow.zuoshu.entry.NextStepWidget
import com.lexflow.zuoshu.entry.ScreenshotWatch
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.launch

open class ZuoShuApp : Application() {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    open val graph: Graph by lazy { Graph(this) }

    override fun onCreate() {
        super.onCreate()
        scope.launch {
            graph.files.clearExposed()
            // 事情一有变化，提醒、桌面小组件和分享面板跟着更新。
            launch {
                graph.desk.board.collectLatest { board ->
                    graph.reminders.plan()
                    NextStepWidget.refresh(this@ZuoShuApp)
                    DirectShare.publish(this@ZuoShuApp, board)
                }
            }
            launch { graph.settings.settings.distinctUntilChangedBy { it.watchScreenshots }.collectLatest { ScreenshotWatch.set(this@ZuoShuApp, it.watchScreenshots) } }
        }
    }

    /** 应用退到后台、系统要收回内存时，先放掉模型，下次用到再装。 */
    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level >= ComponentCallbacks2.TRIM_MEMORY_BACKGROUND) scope.launch { graph.reader.release() }
    }
}

val Context.graph: Graph get() = (applicationContext as ZuoShuApp).graph
