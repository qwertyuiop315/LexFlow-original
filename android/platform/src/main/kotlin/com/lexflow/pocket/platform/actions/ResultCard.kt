package com.lexflow.pocket.platform.actions

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
import android.text.StaticLayout
import android.text.TextPaint
import androidx.core.graphics.createBitmap
import androidx.core.graphics.toColorInt
import androidx.core.graphics.withTranslation
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.Verdict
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
    private const val COLUMN = WIDTH - 2 * MARGIN
    private const val GAP = 36
    private const val ROUND = 28f
    private const val MOST_CARDS = 3
    private const val PICTURE_WIDTH = 300
    private const val PICTURE_HEIGHT = 360
    private const val RISK = "先别转钱、别给验证码。用手机里本来就存着的号码打给本人，问一件只有你们知道的事。"
    private val INK = "#0F1014".toColorInt()
    private val FAINT = "#6B707C".toColorInt()

    /** 和应用里一个意思：蓝的能当场核对，黄的只是线索，灰的没有依据，红的要先停手。 */
    private enum class Tone(soft: String, ink: String) {
        CHECKED("#EBEFFF", "#1A33CC"),
        CLUE("#FFF5D8", "#7A5200"),
        NONE("#F3F4F7", "#555A66"),
        ALARM("#FFECE7", "#B92B06"),
        ;

        val soft = soft.toColorInt()
        val ink = ink.toColorInt()
    }

    /** 画好存成临时文件，返回等用户确认的分享动作。 */
    fun share(files: EvidenceFiles, inspection: Inspection, sha256: String, preview: ByteArray?, reviewed: Boolean = false): ExternalAction {
        val picture = png(inspection, sha256, preview, if (reviewed) "工作台复核过原文件" else "手机初查")
        val file = files.expose("核验卡.png") { it.write(picture) }
        return ExternalAction.ShareFiles(listOf(file.path), words(inspection), "转给家人或群里")
    }

    /** 和图上写的是同一套话，图打不开的人也看得到。 */
    fun words(inspection: Inspection): String {
        val what = "这${inspection.media.unit}${inspection.media.label}"
        val stop = if (inspection.risky) "先别转钱、别给验证码，用原来存着的号码打给本人问清楚。\n" else ""
        return "${what}我用 LexFlow 看过：${inspection.verdict.label}。${inspection.verdict.meaning}\n$stop${shown(inspection).joinToString("\n") { "· ${told(it)}" }}".trim()
    }

    /** 能核对的排前面。模型的分数写明只当线索，和标识说法不一样时，看的人才不会糊涂。 */
    private fun shown(inspection: Inspection): List<EvidenceCard> =
        inspection.cards.filter { it.basis != Basis.QUALITY }.sortedByDescending { it.basis.checkable }.take(MOST_CARDS)

    private fun told(card: EvidenceCard): String = if (card.basis.checkable) card.observation else "只当线索：${card.observation}"

    private fun toneOf(verdict: Verdict): Tone =
        when (verdict) {
            Verdict.DECLARED, Verdict.CAPTURED -> Tone.CHECKED
            Verdict.CLUES -> Tone.CLUE
            Verdict.NOTHING, Verdict.UNCLEAR -> Tone.NONE
        }

    private fun png(inspection: Inspection, sha256: String, preview: ByteArray?, by: String): ByteArray {
        val at = inspection.at.atZone(ZoneId.systemDefault())
        val inner = COLUMN - 2 * GAP
        val blocks =
            buildList {
                if (inspection.risky) add(Panel(text(RISK, 40f, Tone.ALARM.ink, inner, bold = true), Tone.ALARM))
                shown(inspection).forEach { add(Fact(if (it.basis.checkable) Tone.CHECKED else Tone.CLUE, text(it.basis.label, 30f, FAINT, COLUMN), text(told(it), 40f, INK, COLUMN))) }
                inspection.cards.firstOrNull()?.let { add(Panel(text("要知道的：${it.limit}", 32f, Tone.NONE.ink, inner), Tone.NONE)) }
                val moment = "${at.year} 年 ${at.monthValue} 月 ${at.dayOfMonth} 日 %02d:%02d".format(at.hour, at.minute)
                add(Plain(text("${inspection.media.label}指纹 SHA-256\n$sha256\n$moment　LexFlow $by，不是司法鉴定", 26f, FAINT, COLUMN)))
            }
        val top = Headline(inspection.verdict, preview?.let { BitmapFactory.decodeByteArray(it, 0, it.size) })
        val sheet = createBitmap(WIDTH, top.height + GAP + blocks.sumOf { it.height + GAP } + GAP)
        Canvas(sheet).apply {
            drawColor(Color.WHITE)
            top.draw(this)
            withTranslation(MARGIN.toFloat(), (top.height + GAP).toFloat()) {
                blocks.forEach { block ->
                    block.draw(this)
                    translate(0f, (block.height + GAP).toFloat())
                }
            }
        }
        return ByteArrayOutputStream().use { output ->
            sheet.compress(Bitmap.CompressFormat.PNG, 100, output)
            output.toByteArray()
        }
    }

    /** 图上的一块。 */
    private interface Block {
        val height: Int

        fun draw(canvas: Canvas)
    }

    /** 最上面一整条：左边是送检的画面，右边是结论。没有画面就只写结论。 */
    private class Headline(verdict: Verdict, private val picture: Bitmap?) : Block {
        private val tone = toneOf(verdict)

        /** 按比例缩进方框里，不裁也不变形，免得把要紧的地方切掉。 */
        private val scale = picture?.let { minOf(PICTURE_WIDTH.toFloat() / it.width, PICTURE_HEIGHT.toFloat() / it.height) } ?: 0f
        private val wide = ((picture?.width ?: 0) * scale).toInt()
        private val tall = ((picture?.height ?: 0) * scale).toInt()
        private val left = MARGIN + if (picture == null) 0 else wide + GAP
        private val label = text(verdict.label, 68f, tone.ink, WIDTH - MARGIN - left, bold = true)
        private val meaning = text(verdict.meaning, 36f, tone.ink, WIDTH - MARGIN - left)
        private val words = label.height + meaning.height
        override val height = 2 * MARGIN + maxOf(words, tall)

        override fun draw(canvas: Canvas) {
            canvas.drawRect(0f, 0f, WIDTH.toFloat(), height.toFloat(), fill(tone.soft))
            picture?.let {
                val place = RectF(MARGIN.toFloat(), (height - tall) / 2f, (MARGIN + wide).toFloat(), (height + tall) / 2f)
                canvas.save()
                canvas.clipPath(Path().apply { addRoundRect(place, ROUND, ROUND, Path.Direction.CW) })
                canvas.drawBitmap(it, null, place, Paint(Paint.FILTER_BITMAP_FLAG))
                canvas.restore()
            }
            canvas.withTranslation(left.toFloat(), (height - words) / 2f) {
                label.draw(this)
                translate(0f, label.height.toFloat())
                meaning.draw(this)
            }
        }
    }

    /** 带底色的一段话。 */
    private class Panel(private val words: StaticLayout, private val tone: Tone) : Block {
        override val height = words.height + 2 * GAP

        override fun draw(canvas: Canvas) {
            canvas.drawRoundRect(RectF(0f, 0f, COLUMN.toFloat(), height.toFloat()), ROUND, ROUND, fill(tone.soft))
            canvas.withTranslation(GAP.toFloat(), GAP.toFloat()) { words.draw(this) }
        }
    }

    /** 一条依据：上面一行小字是从哪里来的，下面是看到了什么。 */
    private class Fact(private val tone: Tone, private val basis: StaticLayout, private val seen: StaticLayout) : Block {
        override val height = basis.height + seen.height

        override fun draw(canvas: Canvas) {
            canvas.drawCircle(DOT, basis.height / 2f, DOT, fill(tone.ink))
            canvas.withTranslation(DOT * 4, 0f) { basis.draw(this) }
            canvas.withTranslation(0f, basis.height.toFloat()) { seen.draw(this) }
        }
    }

    private class Plain(private val words: StaticLayout) : Block {
        override val height = words.height

        override fun draw(canvas: Canvas) = words.draw(canvas)
    }

    private const val DOT = 8f

    private fun fill(color: Int) = Paint(Paint.ANTI_ALIAS_FLAG).apply { this.color = color }

    private fun text(text: String, size: Float, tone: Int, width: Int, bold: Boolean = false): StaticLayout {
        val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { textSize = size; color = tone; typeface = if (bold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT }
        return StaticLayout.Builder.obtain(text, 0, text.length, paint, width).setLineSpacing(0f, 1.35f).build()
    }
}
