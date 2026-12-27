package com.lexflow.pocket.entry

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.lexflow.pocket.PocketApp
import com.lexflow.pocket.desk.Desk
import com.lexflow.pocket.graph
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Outcome
import com.lexflow.pocket.matter.Reminder
import com.lexflow.pocket.matter.ReminderPlan
import com.lexflow.pocket.platform.storage.NoteDao
import com.lexflow.pocket.platform.storage.RemindedRow
import java.time.Clock
import java.time.Duration
import java.time.LocalDateTime
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

/** 只排最近的一条提醒，弹完再排下一条。不常驻后台，不需要精确闹钟权限。 */
class ReminderSchedule(private val context: Context, private val desk: Desk, private val notes: NoteDao, private val notifier: Notifier, private val clock: Clock) {
    suspend fun plan() {
        val next = upcoming().firstOrNull { it.at > now() }
        if (next == null) {
            WorkManager.getInstance(context).cancelUniqueWork(WORK)
        } else {
            val request = OneTimeWorkRequestBuilder<ReminderWorker>().setInitialDelay(Duration.between(now(), next.at)).build()
            WorkManager.getInstance(context).enqueueUniqueWork(WORK, ExistingWorkPolicy.REPLACE, request)
        }
    }

    /** 弹出到点的提醒。关机错过的，开机后补弹最近三天的。 */
    suspend fun fire(): List<Reminder> {
        desk.refreshDay()
        val due = upcoming().filter { it.at <= now() && it.at >= now().minusDays(CATCH_UP_DAYS) }
        val fresh = due.filter { notes.markReminded(RemindedRow(it.key, clock.millis())) >= 0 }
        fresh.groupBy { it.matter }.values.forEach { own -> notifier.remind(own.last()) }
        plan()
        return fresh
    }

    private suspend fun upcoming(): List<Reminder> = desk.board.first().flatMap(ReminderPlan::of).sortedBy { it.at }

    private fun now() = LocalDateTime.now(clock)

    private companion object {
        const val WORK = "next-reminder"
        const val CATCH_UP_DAYS = 3L
    }
}

class ReminderWorker(context: Context, parameters: WorkerParameters) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result {
        applicationContext.graph.reminders.fire()
        return Result.success()
    }
}

/** 通知上的按钮，不用打开应用就能回答。 */
class ReminderActions : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val matter = intent.getStringExtra(EXTRA_MATTER) ?: return
        val graph = context.graph
        val pending = goAsync()
        (context.applicationContext as PocketApp).scope.launch {
            try {
                if (graph.desk.assess(matter) == null) return@launch
                when (intent.action) {
                    SOLVED -> graph.desk.record(matter, MatterEvent.Settled(Outcome.SOLVED, graph.desk.today))
                    LATER -> graph.desk.record(matter, MatterEvent.Snoozed(graph.desk.today.plusDays(LATER_DAYS)))
                }
                graph.notifier.cancel(matter)
                graph.reminders.plan()
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        const val SOLVED = "com.lexflow.pocket.SOLVED"
        const val LATER = "com.lexflow.pocket.LATER"
        const val LATER_DAYS = 3L
        private const val EXTRA_MATTER = "matter"

        fun intent(context: Context, action: String, matter: String): PendingIntent =
            PendingIntent.getBroadcast(
                context,
                (matter + action).hashCode(),
                Intent(context, ReminderActions::class.java).setAction(action).putExtra(EXTRA_MATTER, matter),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
            )
    }
}
