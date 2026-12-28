package com.lexflow.pocket.check

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.content.IntentCompat
import androidx.core.content.pm.ShortcutManagerCompat
import com.lexflow.pocket.entry.AppNames
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.platform.inspect.Specimen

/** 从系统各个入口送进来的内容。[from] 是来源应用，[matter] 是用户在分享面板上直接点的那件事，[into] 是要存进哪一格，写成「要件 to 格子」，[sampled] 表示去取刚才的屏幕取样，[sample] 是要看自带的哪个例子。 */
data class Incoming(
    val files: List<Uri> = emptyList(),
    val words: String? = null,
    val arrival: Arrival = Arrival.SHARED,
    val from: String? = null,
    val matter: String? = null,
    val into: Pair<String, String>? = null,
    val sampled: Boolean = false,
    val sample: Samples? = null,
) {
    /** 逐个认出是图片、视频、录音还是文字。认不出的抛出能直接给用户看的说明。 */
    fun specimens(context: Context): List<Specimen> =
        when {
            sample != null -> listOf(sample.open(context))
            files.isNotEmpty() -> files.map { Specimen.file(context.contentResolver, it, arrival) }
            else -> listOfNotNull(words?.takeIf(String::isNotBlank)?.let(Specimen::words))
        }

    companion object {
        const val EXTRA_MATTER = "matter"
        const val EXTRA_SAMPLED = "sampled"
        const val EXTRA_SAMPLE = "sample"
        private const val EXTRA_INTO = "into"
        private const val EXTRA_PICKED = "picked"
        const val MOST_FILES = 9

        /** 这一页对别的应用开放，送来的东西什么样都有可能。读不通的当作什么都没送。 */
        fun from(activity: Activity): Incoming =
            try {
                read(activity)
            } catch (_: RuntimeException) {
                Incoming()
            }

        private fun read(activity: Activity): Incoming {
            val intent = activity.intent
            val base =
                Incoming(
                    arrival = if (intent.getBooleanExtra(EXTRA_PICKED, false)) Arrival.PICKED else Arrival.SHARED,
                    from = AppNames.of(activity.referrer?.host),
                    matter = intent.getStringExtra(ShortcutManagerCompat.EXTRA_SHORTCUT_ID) ?: intent.getStringExtra(EXTRA_MATTER),
                    into = intent.getStringArrayExtra(EXTRA_INTO)?.takeIf { it.size == 2 }?.let { (element, slot) -> element to slot },
                    sampled = intent.getBooleanExtra(EXTRA_SAMPLED, false),
                    sample = Samples.entries.find { it.name == intent.getStringExtra(EXTRA_SAMPLE) },
                )
            return when (intent.action) {
                Intent.ACTION_PROCESS_TEXT -> base.copy(words = intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.toString())
                Intent.ACTION_SEND_MULTIPLE -> base.copy(files = IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java).orEmpty().take(MOST_FILES))
                Intent.ACTION_SEND -> {
                    val stream = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
                    if (stream == null) base.copy(words = intent.getStringExtra(Intent.EXTRA_TEXT)) else base.copy(files = listOf(stream))
                }
                // 应用内部和截图提醒打开时，文件放在 data 里。
                else -> base.copy(files = listOfNotNull(intent.data))
            }
        }

        /** 应用内选好的内容，和从别的应用分享进来走同一条路。 */
        fun fill(intent: Intent, files: List<Uri>, words: String?, matter: String?, into: Pair<String, String>? = null): Intent {
            when {
                files.isNotEmpty() -> intent.setAction(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(files)).putExtra(EXTRA_PICKED, true)
                words != null -> intent.setAction(Intent.ACTION_SEND).putExtra(Intent.EXTRA_TEXT, words)
            }
            into?.let { (element, slot) -> intent.putExtra(EXTRA_INTO, arrayOf(element, slot)) }
            return matter?.let { intent.putExtra(EXTRA_MATTER, it) } ?: intent
        }
    }
}
