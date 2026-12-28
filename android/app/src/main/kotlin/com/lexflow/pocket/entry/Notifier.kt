package com.lexflow.pocket.entry

import android.Manifest
import android.app.Notification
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
import com.lexflow.pocket.check.CheckActivity
import com.lexflow.pocket.matter.Reminder
import com.lexflow.pocket.matter.ReminderKind

/** 全部通知都从这里发。锁屏上只显示「有件事该看看了」，不露出是什么事。 */
class Notifier(private val context: Context) {
    private enum class Topic(val id: String, @param:StringRes val title: Int, val importance: Int) {
        REMINDER("reminders", R.string.channel_reminders, NotificationManagerCompat.IMPORTANCE_HIGH),
        FOUND("found", R.string.channel_found, NotificationManagerCompat.IMPORTANCE_DEFAULT),
        SAMPLING("sampling", R.string.channel_sampling, NotificationManagerCompat.IMPORTANCE_LOW),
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
        if (reminder.kind == ReminderKind.NO_REPLY) {
            builder
                .addAction(0, "已经解决了", ReminderActions.intent(context, ReminderActions.SOLVED, matter))
                .addAction(0, "过三天再说", ReminderActions.intent(context, ReminderActions.LATER, matter))
        }
        post(matter.hashCode(), builder)
    }

    /** 新截图里有值得留意的内容，问要不要细看。 */
    fun found(screenshot: Uri, title: String, body: String) {
        val intent = Intent(context, CheckActivity::class.java).setData(screenshot).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val pending = PendingIntent.getActivity(context, screenshot.hashCode(), intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        post(FOUND_ID, builder(Topic.FOUND, title, body).setContentIntent(pending).addAction(0, "细看", pending))
    }

    /** 正在取样时一直显示的通知，系统要求有它才能看屏幕。 */
    fun sampling(): Notification =
        NotificationCompat.Builder(context, Topic.SAMPLING.id)
            .setSmallIcon(R.drawable.ic_tile)
            .setColor(context.getColor(R.color.brand))
            .setContentTitle(context.getString(R.string.sampling_title))
            .setContentText(context.getString(R.string.sampling_text))
            .setOngoing(true)
            .build()

    /** 取好了。结果页一般会自己弹出来，系统不让弹时从这里点进去。 */
    fun sampled(open: Intent) {
        val pending = PendingIntent.getActivity(context, SAMPLED_ID, open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        post(SAMPLED_ID, builder(Topic.REMINDER, "屏幕上的内容取好了", "点开看结果").setContentIntent(pending))
    }

    fun clearSampled() = manager.cancel(SAMPLED_ID)

    fun cancel(matter: String) = manager.cancel(matter.hashCode())

    fun cancelAll() = manager.cancelAll()

    private fun open(matter: String): PendingIntent =
        PendingIntent.getActivity(context, matter.hashCode(), MainActivity.open(context, matter), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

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
        const val SAMPLED_ID = 2
    }
}
