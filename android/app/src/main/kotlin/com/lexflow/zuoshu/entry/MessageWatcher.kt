package com.lexflow.zuoshu.entry

import android.app.Notification
import android.content.ComponentName
import android.content.Context
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import androidx.core.app.NotificationManagerCompat
import com.lexflow.zuoshu.ZuoShuApp
import com.lexflow.zuoshu.graph
import com.lexflow.zuoshu.matter.SignalReader
import java.time.LocalDate
import java.util.concurrent.ConcurrentHashMap
import kotlinx.coroutines.launch

/**
 * 留意到账和回复。要在应用里打开、还要在系统设置里授权才会工作。
 *
 * 每条通知只和没兑现的事比对一次，全部在手机上完成；对不上的看过就丢，不保存也不上传。
 */
class MessageWatcher : NotificationListenerService() {
    /** 同一件事一天只提醒一次，对方连发几条也不会一直弹。 */
    private val told = ConcurrentHashMap<String, LocalDate>()

    override fun onNotificationPosted(posted: StatusBarNotification) {
        if (posted.packageName == packageName || posted.isOngoing) return
        val extras = posted.notification.extras
        val title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
        val text = (extras.getCharSequence(Notification.EXTRA_BIG_TEXT) ?: extras.getCharSequence(Notification.EXTRA_TEXT))?.toString().orEmpty()
        (application as ZuoShuApp).scope.launch {
            if (!graph.settings.current().watchNotifications) return@launch
            val signal = SignalReader.read(title, text, graph.desk.matters()) ?: return@launch
            val today = graph.desk.today
            if (told.put("${signal.matter.id}/${signal::class}", today) != today) graph.notifier.signal(signal)
        }
    }

    companion object {
        fun component(context: Context) = ComponentName(context, MessageWatcher::class.java)

        fun allowed(context: Context): Boolean = context.packageName in NotificationManagerCompat.getEnabledListenerPackages(context)
    }
}
