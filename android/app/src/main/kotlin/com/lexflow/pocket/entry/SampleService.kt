package com.lexflow.pocket.entry

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.IBinder
import androidx.core.app.ServiceCompat
import androidx.core.content.IntentCompat
import com.lexflow.pocket.PocketApp
import com.lexflow.pocket.check.CheckActivity
import com.lexflow.pocket.check.Incoming
import com.lexflow.pocket.graph
import com.lexflow.pocket.platform.inspect.ScreenSampler
import java.io.IOException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/** 看几秒屏幕，取好样就停。系统要求看屏幕期间必须有一个写明用途的前台服务。 */
class SampleService : Service() {
    private var job: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val data = intent?.let { IntentCompat.getParcelableExtra(it, EXTRA_DATA, Intent::class.java) }
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION else 0
        ServiceCompat.startForeground(this, NOTIFICATION, graph.notifier.sampling(), type)
        if (data == null || job != null) return START_NOT_STICKY
        val manager = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val projection = checkNotNull(manager.getMediaProjection(intent.getIntExtra(EXTRA_CODE, 0), data))
        job =
            (application as PocketApp).scope.launch {
                try {
                    val taken =
                        try {
                            Result.success(ScreenSampler(applicationContext).sample(projection) ?: return@launch)
                        } catch (unreadable: IOException) {
                            Result.failure(unreadable)
                        }
                    graph.offerSample(taken)
                    show()
                } finally {
                    ServiceCompat.stopForeground(this@SampleService, ServiceCompat.STOP_FOREGROUND_REMOVE)
                    stopSelf()
                }
            }
        return START_NOT_STICKY
    }

    /** 刚关掉自己的页面，系统允许在十秒内再打开一个；不允许时就靠通知。 */
    private fun show() {
        val open = Intent(this, CheckActivity::class.java).putExtra(Incoming.EXTRA_SAMPLED, true).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        graph.notifier.sampled(open)
        startActivity(open)
    }

    companion object {
        private const val NOTIFICATION = 3
        private const val EXTRA_CODE = "code"
        private const val EXTRA_DATA = "data"

        fun intent(context: Context, code: Int, data: Intent): Intent = Intent(context, SampleService::class.java).putExtra(EXTRA_CODE, code).putExtra(EXTRA_DATA, data)
    }
}
