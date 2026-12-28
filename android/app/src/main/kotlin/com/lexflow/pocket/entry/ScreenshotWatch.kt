package com.lexflow.pocket.entry

import android.Manifest
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.lexflow.pocket.graph
import com.lexflow.pocket.inspect.LabelReader
import com.lexflow.pocket.inspect.SeenText
import com.lexflow.pocket.language.PloyReader
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.model.isRisky
import com.lexflow.pocket.platform.reading.Images
import java.io.IOException
import java.time.Duration
import java.time.LocalDateTime

/**
 * 截图后自动看一眼，像骗局或者写着是 AI 做的才提醒。默认关闭。
 *
 * 由系统在相册变化时唤起，不常驻后台。只看「截图」目录里新出现的图，
 * 看完没有结果就丢开，不保存、不上传。
 */
class ScreenshotWatch(context: Context, parameters: WorkerParameters) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result {
        val graph = applicationContext.graph
        val settings = graph.settings.current()
        if (!settings.watchScreenshots || access(applicationContext) != Access.ALL) return Result.success()
        val newest = newest(applicationContext, settings.lastScreenshot)
        if (newest != null) {
            graph.settings.update { it.copy(lastScreenshot = newest) }
            look(ContentUris.withAppendedId(IMAGES, newest))
        }
        // 自己还在运行，所以接在后面排，不能用「已有就不排」。
        enqueue(applicationContext, ExistingWorkPolicy.APPEND_OR_REPLACE)
        return Result.success()
    }

    /** 只认字，不跑别的模型：骗术套路和画面上写明的 AI 提示，看字就够了。 */
    private suspend fun look(uri: Uri) {
        val graph = applicationContext.graph
        val image =
            try {
                Images.load(applicationContext.contentResolver, uri).image
            } catch (_: IOException) {
                return
            }
        val screen = graph.reader.read(listOf(image), LocalDateTime.now(graph.clock))
        val lines = screen.screens.single().lines
        val signs = PloyReader.read(lines.joinToString("\n") { it.text })
        val label = LabelReader.read(lines.map { SeenText.of(it.text, it.box, image.width, image.height) })
        val known = screen.stitched.transcript.title?.let { title -> graph.desk.matters().find { it.phase == Phase.WORKING && it.counterpart == title } }
        when {
            isRisky(signs) -> graph.notifier.found(uri, "这段对话像是骗局的套路", signs.take(MOST_SIGNS).joinToString("、") { it.ploy.label } + "。先别照做，点开看看")
            // 聊天里提到一句「AI 生成的」不值得打扰人。
            label?.verdict == Verdict.DECLARED -> graph.notifier.found(uri, "这张截图里写着是 AI 做的", label.cards.first().observation)
            known != null -> graph.notifier.found(uri, "这是「${known.title}」的新消息吧？", "记下来，看看怎么应对")
        }
    }

    /** 用户给了多大范围的照片权限。安卓 14 起可以只选几张，那样看不到新截的图。 */
    enum class Access { ALL, SOME, NONE }

    companion object {
        private const val WORK = "screenshots"
        private const val MOST_SIGNS = 3
        private val IMAGES = MediaStore.Images.Media.EXTERNAL_CONTENT_URI

        fun permissions(): Array<String> =
            when {
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE -> arrayOf(Manifest.permission.READ_MEDIA_IMAGES, Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED)
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU -> arrayOf(Manifest.permission.READ_MEDIA_IMAGES)
                else -> arrayOf(Manifest.permission.READ_EXTERNAL_STORAGE)
            }

        fun access(context: Context): Access {
            val granted = permissions().map { ContextCompat.checkSelfPermission(context, it) == PackageManager.PERMISSION_GRANTED }
            return if (granted.first()) Access.ALL else if (granted.any { it }) Access.SOME else Access.NONE
        }

        /** 手机里最新一张截图的编号。打开功能时先记下它，之前就有的截图不看。 */
        fun latest(context: Context): Long = newest(context, 0) ?: 0

        private fun newest(context: Context, after: Long): Long? {
            val folder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) MediaStore.Images.Media.RELATIVE_PATH else MediaStore.Images.Media.BUCKET_DISPLAY_NAME
            val id = MediaStore.Images.Media._ID
            return context.contentResolver
                .query(IMAGES, arrayOf(id), "$id > ? AND ($folder LIKE ? OR $folder LIKE ?)", arrayOf("$after", "%Screenshot%", "%截图%"), "$id DESC")
                ?.use { rows -> if (rows.moveToFirst()) rows.getLong(0) else null }
        }

        /** 打开时排一个「相册有变化时」的任务，已经排着的不重复排；每跑一次再排下一次。 */
        fun set(context: Context, on: Boolean) {
            if (on) enqueue(context, ExistingWorkPolicy.KEEP) else WorkManager.getInstance(context).cancelUniqueWork(WORK)
        }

        private fun enqueue(context: Context, policy: ExistingWorkPolicy) {
            val changed =
                Constraints.Builder()
                    .addContentUriTrigger(IMAGES, triggerForDescendants = true)
                    .setTriggerContentUpdateDelay(Duration.ofSeconds(1))
                    .setTriggerContentMaxDelay(Duration.ofSeconds(5))
                    .build()
            WorkManager.getInstance(context).enqueueUniqueWork(WORK, policy, OneTimeWorkRequestBuilder<ScreenshotWatch>().setConstraints(changed).build())
        }
    }
}
