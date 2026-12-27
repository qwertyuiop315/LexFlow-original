package com.lexflow.pocket.entry

import android.Manifest
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.annotation.StringRes
import androidx.core.app.NotificationChannelCompat
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.lexflow.pocket.MainActivity
import com.lexflow.pocket.R
import com.lexflow.pocket.capture.CaptureActivity
import com.lexflow.pocket.matter.Reminder
import com.lexflow.pocket.matter.ReminderKind
import com.lexflow.pocket.matter.Signal

/** 全部通知都从这里发。锁屏上只显示「有件事到日子了」，不露出谁欠了多少钱。 */
class Notifier(private val context: Context) {
    private enum class Topic(val id: String, @param:StringRes val title: Int, val importance: Int) {
        REMINDER("reminders", R.string.channel_reminders, NotificationManagerCompat.IMPORTANCE_HIGH),
        FOUND("found", R.string.channel_found, NotificationManagerCompat.IMPORTANCE_DEFAULT),
    }

    private val manager = NotificationManagerCompat.from(context)

    val allowed: Boolean
        get() =
            manager.areNotificationsEnabled() &&
                (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU || ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)

    init {
        manager.createNotificationChannelsCompat(Topic.entries.map { NotificationChannelCompat.Builder(it.id, it.importance).setName(context.getString(it.title)).build() })
    }

    fun remind(reminder: Reminder) {
        val matter = reminder.matter
        val builder = builder(Topic.REMINDER, reminder.title, reminder.body).setContentIntent(open(matter))
        if (reminder.kind == ReminderKind.DUE) {
            builder
                .addAction(0, "已兑现", ReminderActions.intent(context, ReminderActions.KEPT, matter))
                .addAction(0, "还没有", open(matter, MainActivity.ACTION_NOT_KEPT))
                .addAction(0, "明天再问", ReminderActions.intent(context, ReminderActions.TOMORROW, matter))
        }
        post(matter.hashCode(), builder)
    }

    /** 从通知里看到一笔对得上的钱，或者等的人来消息了。 */
    fun signal(signal: Signal) {
        val matter = signal.matter
        val builder =
            when (signal) {
                is Signal.LooksPaid ->
                    builder(Topic.FOUND, "${matter.counterpart}是不是把 ${signal.amount} 给你了？", "刚看到一笔 ${signal.amount} 到账，和「${matter.title}」对得上")
                        .addAction(0, "是，已兑现", ReminderActions.intent(context, ReminderActions.KEPT, matter.id))
                is Signal.NewMessage -> builder(Topic.FOUND, "${matter.counterpart}发来消息了", "把聊天截图分享给 LexFlow，看看怎么回")
            }
        post(matter.id.hashCode(), builder.setContentIntent(open(matter.id)))
    }

    /** 新截图里有人答应了什么，问要不要留底。 */
    fun found(screenshot: Uri, title: String, body: String) {
        val intent = Intent(context, CaptureActivity::class.java).setData(screenshot).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val pending = PendingIntent.getActivity(context, screenshot.hashCode(), intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        post(FOUND_ID, builder(Topic.FOUND, title, body).setContentIntent(pending).addAction(0, "留个底", pending))
    }

    fun cancel(matter: String) = manager.cancel(matter.hashCode())

    fun cancelAll() = manager.cancelAll()

    private fun open(matter: String, action: String? = null): PendingIntent =
        PendingIntent.getActivity(
            context,
            (matter + action).hashCode(),
            MainActivity.open(context, matter).setAction(action),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )

    private fun builder(topic: Topic, title: String, body: String): NotificationCompat.Builder {
        val locked = NotificationCompat.Builder(context, topic.id).setSmallIcon(R.drawable.ic_tile).setContentTitle(context.getString(R.string.notification_locked)).build()
        return NotificationCompat.Builder(context, topic.id)
            .setSmallIcon(R.drawable.ic_tile)
            .setColor(context.getColor(R.color.brand))
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(locked)
            .setAutoCancel(true)
    }

    private fun post(id: Int, builder: NotificationCompat.Builder) {
        if (allowed) {
            try {
                manager.notify(id, builder.build())
            } catch (_: SecurityException) {
                // 刚检查过权限，用户恰好在这时关掉了，不弹就是。
            }
        }
    }

    private companion object {
        const val FOUND_ID = 1
    }
}
