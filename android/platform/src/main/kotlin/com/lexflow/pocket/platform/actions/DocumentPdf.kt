package com.lexflow.pocket.platform.actions

import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import androidx.core.graphics.withTranslation
import java.io.ByteArrayOutputStream

/** 把写好的文书排成 A4 的 PDF，可以直接打印、签字、寄出。正文开头若已写了标题，不重复排。 */
object DocumentPdf {
    // A4 纸，单位是 1/72 英寸。
    private const val WIDTH = 595
    private const val HEIGHT = 842
    private const val MARGIN = 72
    private const val TITLE_GAP = 24f

    fun render(title: String, text: String): ByteArray {
        val column = WIDTH - 2 * MARGIN
        val heading = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { textSize = 20f; typeface = Typeface.create(Typeface.SERIF, Typeface.BOLD) }
        val body = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { textSize = 12f; typeface = Typeface.SERIF }
        val top = StaticLayout.Builder.obtain(title, 0, title.length, heading, column).setAlignment(Layout.Alignment.ALIGN_CENTER).build()
        val content = text.trimStart().removePrefix(title).trimStart()
        val lines = StaticLayout.Builder.obtain(content, 0, content.length, body, column).setLineSpacing(0f, 1.5f).build()
        val document = PdfDocument()
        var line = 0
        var number = 1
        while (line < lines.lineCount) {
            val page = document.startPage(PdfDocument.PageInfo.Builder(WIDTH, HEIGHT, number).create())
            val offset = MARGIN + if (number == 1) top.height + TITLE_GAP else 0f
            if (number == 1) page.canvas.withTranslation(MARGIN.toFloat(), MARGIN.toFloat()) { top.draw(this) }
            val from = lines.getLineTop(line)
            val room = HEIGHT - MARGIN - offset
            // 一行不能被切成两半，放不下的整行挪到下一页。
            var end = line + 1
            while (end < lines.lineCount && lines.getLineBottom(end) - from <= room) end++
            page.canvas.withTranslation(MARGIN.toFloat(), offset - from) {
                clipRect(0f, from.toFloat(), column.toFloat(), lines.getLineBottom(end - 1).toFloat())
                lines.draw(this)
            }
            document.finishPage(page)
            line = end
            number++
        }
        return ByteArrayOutputStream().use { output ->
            document.writeTo(output)
            document.close()
            output.toByteArray()
        }
    }
}
