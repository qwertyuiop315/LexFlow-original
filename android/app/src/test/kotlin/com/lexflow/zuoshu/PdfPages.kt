package com.lexflow.zuoshu

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.pdf.PdfDocument
import androidx.core.graphics.createBitmap
import java.io.File
import java.io.OutputStream
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.util.ReflectionHelpers
import org.robolectric.util.ReflectionHelpers.ClassParameter

/** 测试环境里没有系统的 PDF 组件，改成画到图片上，每一页存成 build/shots 里的一张图，供人检查版面。 */
@Implements(PdfDocument::class)
class PdfPages {
    private val pages = mutableListOf<Bitmap>()

    @Implementation
    fun startPage(info: PdfDocument.PageInfo): PdfDocument.Page {
        val paper = createBitmap(info.pageWidth * SCALE, info.pageHeight * SCALE).apply { eraseColor(Color.WHITE) }
        pages += paper
        val canvas = Canvas(paper).apply { scale(SCALE.toFloat(), SCALE.toFloat()) }
        return ReflectionHelpers.callConstructor(PdfDocument.Page::class.java, ClassParameter.from(Canvas::class.java, canvas), ClassParameter.from(PdfDocument.PageInfo::class.java, info))
    }

    @Implementation fun finishPage(@Suppress("unused") page: PdfDocument.Page) = Unit

    @Implementation
    fun writeTo(out: OutputStream) {
        pages.forEachIndexed { index, paper -> File("build/shots/pdf-page-${index + 1}.png").outputStream().use { paper.compress(Bitmap.CompressFormat.PNG, 100, it) } }
        out.write("%PDF".toByteArray())
    }

    @Implementation fun close() = Unit

    private companion object {
        const val SCALE = 2
    }
}
