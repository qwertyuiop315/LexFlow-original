package com.lexflow.pocket.entry

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import androidx.core.app.Person
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.createBitmap
import androidx.core.graphics.drawable.IconCompat
import com.lexflow.pocket.MainActivity
import com.lexflow.pocket.R
import com.lexflow.pocket.desk.needsYou
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.ui.parts.initial

/** 把在办的事放进系统分享面板：分享截图时直接点「房东李姐」，就接着那件事往下记。 */
object DirectShare {
    private const val CATEGORY = "com.lexflow.pocket.category.MATTER"
    private const val SIDE = 192

    fun publish(context: Context, board: List<Assessment>) {
        val most = ShortcutManagerCompat.getMaxShortcutCountPerActivity(context).coerceAtMost(4)
        val open = board.filter { it.matter.outcome == null }.sortedByDescending { it.needsYou }.take(most)
        val shortcuts =
            open.mapIndexed { rank, assessment ->
                val matter = assessment.matter
                val icon = IconCompat.createWithAdaptiveBitmap(face(context, initial(matter.counterpart)))
                ShortcutInfoCompat.Builder(context, matter.id)
                    .setShortLabel(matter.counterpart.ifEmpty { matter.title })
                    .setLongLabel("${matter.counterpart} · ${matter.title}")
                    .setIcon(icon)
                    .setPerson(Person.Builder().setName(matter.counterpart).setIcon(icon).build())
                    .setCategories(setOf(CATEGORY))
                    .setIntent(MainActivity.open(context, matter.id).setAction(MainActivity.ACTION_OPEN))
                    .setLongLived(true)
                    .setRank(rank)
                    .build()
            }
        ShortcutManagerCompat.setDynamicShortcuts(context, shortcuts)
    }

    /** 从分享面板点进来过的，系统会把它往前排。 */
    fun used(context: Context, matter: String) = ShortcutManagerCompat.reportShortcutUsed(context, matter)

    private fun face(context: Context, letter: String): Bitmap =
        createBitmap(SIDE, SIDE).also { bitmap ->
            val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE; textSize = SIDE * 0.36f; textAlign = Paint.Align.CENTER; isFakeBoldText = true }
            Canvas(bitmap).apply {
                drawColor(context.getColor(R.color.brand))
                drawText(letter, SIDE / 2f, SIDE / 2f - (paint.ascent() + paint.descent()) / 2, paint)
            }
        }
}
