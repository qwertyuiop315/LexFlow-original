package com.lexflow.zuoshu.ui.matter

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathOperation
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import com.lexflow.zuoshu.R
import com.lexflow.zuoshu.matter.ElementStatus
import com.lexflow.zuoshu.matter.EvidenceBoard
import com.lexflow.zuoshu.ui.parts.Glyph
import com.lexflow.zuoshu.ui.parts.Hint
import com.lexflow.zuoshu.ui.theme.Look

/** 证据拼图：每块是一个要让人相信的事实。蓝的够了，黄的有一点，灰的还空着。 */
@Composable
fun Puzzle(board: EvidenceBoard, onOpen: (element: String) -> Unit) {
    val rows = board.elements.chunked(2)
    Column(verticalArrangement = Arrangement.spacedBy(GAP)) {
        rows.forEachIndexed { index, row ->
            Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), Arrangement.spacedBy(GAP)) {
                row.forEachIndexed { column, status ->
                    val shape =
                        PieceShape(
                            left = column > 0,
                            right = column == 0 && row.size > 1,
                            // 单独占一整行的那块，要同时接住上面两块。
                            top = if (index == 0) emptyList() else if (row.size == 1) listOf(0.25f, 0.75f) else listOf(0.5f),
                            bottom = index < rows.lastIndex,
                        )
                    Piece(status, shape, Modifier.weight(1f).fillMaxHeight()) { onOpen(status.element.id) }
                }
            }
        }
    }
}

private val GAP = 3.dp

@Composable
private fun Piece(status: ElementStatus, shape: Shape, modifier: Modifier, onClick: () -> Unit) {
    val count = status.slots.sumOf { it.evidence.size }
    val tone = if (status.proven) Look.colors.confirmed else if (count > 0) Look.colors.pending else Look.colors.idle
    val state = if (status.proven) "材料够了" else if (count > 0) "有 $count 份，还不够" else "还空着"
    Column(
        modifier
            .background(tone.soft, shape)
            .clickable(role = Role.Button, onClickLabel = "看看要哪些材料", onClick = onClick)
            .heightIn(min = 92.dp)
            .padding(horizontal = 18.dp, vertical = 16.dp)
            .semantics(mergeDescendants = true) { contentDescription = "${status.element.title}，$state" },
        Arrangement.SpaceBetween,
    ) {
        Text(status.element.title, color = tone.text, style = Look.text.titleSmall)
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
            Glyph(if (status.proven) R.drawable.ic_check else R.drawable.ic_add, tint = tone.text, size = 14.dp)
            Hint(state, color = tone.text)
        }
    }
}

/** 一块拼图的外形：右边、下边凸出一个圆头，左边、上边留出凹口接住别的块。 */
private class PieceShape(private val left: Boolean, private val right: Boolean, private val top: List<Float>, private val bottom: Boolean) : Shape {
    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline {
        val knob = with(density) { 8.dp.toPx() }
        val gap = with(density) { GAP.toPx() }
        val corner = with(density) { 12.dp.toPx() }

        fun circle(x: Float, y: Float, radius: Float) = Path().apply { addOval(Rect(Offset(x, y), radius)) }
        var path = Path().apply { addRoundRect(RoundRect(Rect(Offset.Zero, size), CornerRadius(corner))) }
        if (right) path = Path.combine(PathOperation.Union, path, circle(size.width + knob * INSET, size.height / 2, knob))
        if (bottom) path = Path.combine(PathOperation.Union, path, circle(size.width / 2, size.height + knob * INSET, knob))
        if (left) path = Path.combine(PathOperation.Difference, path, circle(knob * INSET - gap, size.height / 2, knob + gap))
        top.forEach { path = Path.combine(PathOperation.Difference, path, circle(size.width * it, knob * INSET - gap, knob + gap)) }
        return Outline.Generic(path)
    }

    private companion object {
        /** 圆头露出来多少，露出大半才像拼图。 */
        const val INSET = 0.45f
    }
}
