package com.lexflow.pocket

import android.graphics.Bitmap
import androidx.compose.ui.platform.ViewRootForTest
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import kotlin.math.pow

/**
 * 从截图上量每段文字和它底色的对比度。
 *
 * 只看代码里写的颜色查不出「忘了设颜色」，量画出来的像素才算数。
 */
internal object Legibility {
    /** 看不清的文字，连同量到的对比度。停用的按钮本来就该淡，不算。 */
    fun unreadable(screen: Bitmap, texts: List<SemanticsNode>): List<String> =
        texts.filterNot(::disabled).mapNotNull { node ->
            val contrast = contrast(screen, node) ?: return@mapNotNull null
            if (contrast < ENOUGH) "「${node.config[SemanticsProperties.Text].joinToString("")}」${"%.1f".format(contrast)}" else null
        }

    private fun disabled(node: SemanticsNode): Boolean = generateSequence(node) { it.parent }.any { it.config.getOrNull(SemanticsProperties.Disabled) != null }

    /** 出现最多的颜色当底色，和它差得最远的当字色。滚出屏幕、只露一点边的不量。 */
    private fun contrast(screen: Bitmap, node: SemanticsNode): Double? {
        // 对话框是单独的小窗口，画在屏幕正中，节点的位置却从窗口左上角算起。
        val window = (node.root as ViewRootForTest).view.rootView
        val bounds = node.boundsInWindow.translate((screen.width - window.width) / 2f, (screen.height - window.height) / 2f)
        val columns = bounds.left.toInt().coerceAtLeast(0) until bounds.right.toInt().coerceAtMost(screen.width)
        val rows = bounds.top.toInt().coerceAtLeast(0) until bounds.bottom.toInt().coerceAtMost(screen.height)
        if (columns.count() < SLIVER || rows.count() < SLIVER) return null
        val pixels = IntArray(columns.count() * rows.count())
        screen.getPixels(pixels, 0, columns.count(), columns.first, rows.first, columns.count(), rows.count())
        val shades = pixels.toList().groupingBy { it }.eachCount()
        val background = luminance(shades.maxBy { it.value }.key)
        return shades.keys.maxOf { shade -> luminance(shade).let { (maxOf(it, background) + GLARE) / (minOf(it, background) + GLARE) } }
    }

    /** 相对亮度，算法见 WCAG 2.2。 */
    private fun luminance(rgb: Int): Double =
        listOf(16 to 0.2126, 8 to 0.7152, 0 to 0.0722).sumOf { (shift, weight) ->
            val part = (rgb shr shift and 0xFF) / 255.0
            weight * if (part <= 0.04045) part / 12.92 else ((part + 0.055) / 1.055).pow(2.4)
        }

    /** WCAG 2.2 对正文的要求。 */
    private const val ENOUGH = 4.5
    private const val GLARE = 0.05
    private const val SLIVER = 24
}
