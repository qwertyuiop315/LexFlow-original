package com.lexflow.pocket.capture

import android.app.Activity
import android.content.Intent
import android.net.Uri
import androidx.core.content.IntentCompat
import androidx.core.content.pm.ShortcutManagerCompat
import com.lexflow.pocket.entry.AppNames

/** 从系统各个入口送进来的内容。[from] 是来源应用，[matter] 是用户在分享面板上直接点的那件事。 */
data class Incoming(val pictures: List<Uri> = emptyList(), val words: String? = null, val archive: Uri? = null, val from: String? = null, val matter: String? = null) {
    val isEmpty: Boolean get() = pictures.isEmpty() && words.isNullOrBlank() && archive == null

    companion object {
        const val EXTRA_MATTER = "matter"
        private const val MOST_PICTURES = 12

        fun from(activity: Activity): Incoming {
            val intent = activity.intent
            val base =
                Incoming(
                    from = AppNames.of(activity.referrer?.host),
                    matter = intent.getStringExtra(ShortcutManagerCompat.EXTRA_SHORTCUT_ID) ?: intent.getStringExtra(EXTRA_MATTER),
                )
            return when (intent.action) {
                Intent.ACTION_PROCESS_TEXT -> base.copy(words = intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.toString())
                Intent.ACTION_SEND_MULTIPLE ->
                    base.copy(pictures = IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java).orEmpty().take(MOST_PICTURES))
                Intent.ACTION_SEND -> {
                    val stream = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
                    when {
                        stream == null -> base.copy(words = intent.getStringExtra(Intent.EXTRA_TEXT))
                        intent.type == "application/zip" -> base.copy(archive = stream)
                        else -> base.copy(pictures = listOf(stream))
                    }
                }
                // 应用内部、磁贴和截图提醒打开时，图片放在 data 里。
                else -> base.copy(pictures = listOfNotNull(intent.data))
            }
        }
    }
}
