package com.lexflow.pocket.platform.actions

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.text.StaticLayout
import android.text.TextPaint
import androidx.core.graphics.createBitmap
import androidx.core.graphics.toColorInt
import androidx.core.graphics.withTranslation
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.platform.storage.EvidenceFiles
import java.io.ByteArrayOutputStream
import java.time.ZoneId

/**
 * 核验卡：一张能直接发到家人群里的图。
 *
 * 写着看到了什么、说明不了什么、该怎么做，附上文件指纹，收到的人可以拿同一个文件再核对一遍。
 */
object ResultCard {
    private const val WIDTH = 1080
    private const val MARGIN = 72
    private const val PICTURE = 300
    private const val GAP = 36f
    private const val MOST_CARDS = 3
    private val INK = "#0F1014".toColorInt()
    private val SOFT = "#555A66".toColorInt()
    private val FAINT = "#6B707C".toColorInt()
    private val NOTE = "#FFE27A".toColorInt()
    private val ALARM = "#FFECE7".toColorInt()
    private val ALARM_INK = "#B92B06".toColorInt()

    /** 画好存成临时文件，返回等用户确认的分享动作。 */
    fun share(files: EvidenceFiles, inspection: Inspection, sha256: String, preview: ByteArray?, reviewed: Boolean = false): ExternalAction {
        val picture = png(inspection, sha256, preview, if (reviewed) "工作台复核过原文件" else "手机初查")
        val file = files.expose("核验卡.png") { it.write(picture) }
        return ExternalAction.ShareFiles(listOf(file.path), words(inspection), "转给家人或群里")
    }

    /** 和图上写的是同一套话，图打不开的人也看得到。 */
    fun words(inspection: Inspection): String {
        val seen = inspection.cards.filter { it.basis != Basis.QUALITY }.take(MOST_CARDS).joinToString("\n") { "· ${it.observation}" }
        val stop = if (inspection.risky) "先别转钱、别给验证码，用原来存着的号码打给本人问清楚。\n" else ""
        return "这份${inspection.media.label}我用 LexFlow 看过：${inspection.verdict.label}。${inspection.verdict.meaning}\n$stop$seen".trim()
    }

    private class Line(val text: StaticLayout, val background: Int? = null) {
        val height: Float get() = text.height + if (background == null) 0f else 2 * GAP
    }

    private fun png(inspection: Inspection, sha256: String, preview: ByteArray?, by: String): ByteArray {
        val column = WIDTH - 2 * MARGIN
        val at = inspection.at.atZone(ZoneId.systemDefault())
        val lines =
            buildList {
                add(Line(text(inspection.verdict.label, 68f, INK, column, bold = true)))
                add(Line(text(inspection.verdict.meaning, 38f, SOFT, column)))
                if (inspection.risky) add(Line(text("先别转钱、别给验证码。用手机里本来就存着的号码打给本人，问一件只有你们知道的事。", 40f, ALARM_INK, column - 2 * GAP.toInt(), bold = true), ALARM))
                inspection.cards.filter { it.basis != Basis.QUALITY }.take(MOST_CARDS).forEach { card ->
                    add(Line(text("${card.basis.label}　${card.observation}", 38f, INK, column)))
                }
                inspection.cards.firstOrNull()?.let { add(Line(text("要知道的：${it.limit}", 32f, FAINT, column))) }
                add(
                    Line(
                        text(
                            "${inspection.media.label}指纹 SHA-256\n$sha256\n${at.year} 年 ${at.monthValue} 月 ${at.dayOfMonth} 日 %02d:%02d　LexFlow $by，不是司法鉴定".format(at.hour, at.minute),
                            26f, FAINT, column,
                        ),
                    ),
                )
            }
        val picture = preview?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }
        val top = MARGIN + if (picture == null) 0 else PICTURE + GAP.toInt()
        val height = (top + lines.sumOf { (it.height + GAP).toDouble() } + MARGIN).toInt()
        val sheet = createBitmap(WIDTH, height)
        Canvas(sheet).apply {
            drawColor(Color.WHITE)
            drawRect(0f, 0f, WIDTH.toFloat(), 16f, Paint().apply { color = NOTE })
            picture?.let { drawPicture(it) }
            var y = top.toFloat()
            lines.forEach { line ->
                val inset = if (line.background == null) 0f else GAP
                line.background?.let { tone -> drawRoundRect(RectF(MARGIN.toFloat(), y, (WIDTH - MARGIN).toFloat(), y + line.height), 28f, 28f, Paint(Paint.ANTI_ALIAS_FLAG).apply { color = tone }) }
                withTranslation(MARGIN + inset, y + inset) { line.text.draw(this) }
                y += line.height + GAP
            }
        }
        return ByteArrayOutputStream().use { output ->
            sheet.compress(Bitmap.CompressFormat.PNG, 100, output)
            output.toByteArray()
        }
    }

    /** 按比例缩进方框里，不裁也不变形，免得把要紧的地方切掉。 */
    private fun Canvas.drawPicture(picture: Bitmap) {
        val scale = minOf(PICTURE.toFloat() / picture.height, (WIDTH - 2f * MARGIN) / picture.width)
        val place = RectF(MARGIN.toFloat(), MARGIN.toFloat(), MARGIN + picture.width * scale, MARGIN + picture.height * scale)
        drawBitmap(picture, null, place, Paint(Paint.FILTER_BITMAP_FLAG))
    }

    private fun text(text: String, size: Float, tone: Int, width: Int, bold: Boolean = false): StaticLayout {
        val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { textSize = size; color = tone; typeface = if (bold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT }
        return StaticLayout.Builder.obtain(text, 0, text.length, paint, width).setLineSpacing(0f, 1.35f).build()
    }
}
