package com.lexflow.pocket.ui.parts

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.ui.theme.LightPalette
import com.lexflow.pocket.ui.theme.LocalPalette
import com.lexflow.pocket.ui.theme.Look
import com.lexflow.pocket.ui.theme.Tone

/** 右下角折起来的便签形状。 */
private object NoteShape : Shape {
    private val CORNER = 22.dp
    val FOLD = 24.dp

    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline {
        val corner = with(density) { CORNER.toPx() }
        val fold = with(density) { FOLD.toPx() }
        val path =
            Path().apply {
                moveTo(corner, 0f)
                lineTo(size.width - corner, 0f)
                quadraticTo(size.width, 0f, size.width, corner)
                lineTo(size.width, size.height - fold)
                lineTo(size.width - fold, size.height)
                lineTo(corner, size.height)
                quadraticTo(0f, size.height, 0f, size.height - corner)
                lineTo(0f, corner)
                quadraticTo(0f, 0f, corner, 0f)
                close()
            }
        return Outline.Generic(path)
    }
}

/** 黄色便签，只放「现在最该做的一件事」。深色模式下也是浅底，上面的按钮按浅色画。 */
@Composable
fun StickyNote(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) =
    Column(
        modifier
            .fillMaxWidth()
            .clip(NoteShape)
            .background(Look.colors.note)
            .drawBehind {
                val fold = NoteShape.FOLD.toPx()
                val folded =
                    Path().apply {
                        moveTo(size.width - fold, size.height)
                        lineTo(size.width - fold, size.height - fold)
                        lineTo(size.width, size.height - fold)
                        close()
                    }
                drawPath(folded, Color.Black.copy(alpha = 0.12f))
            }.padding(start = 20.dp, top = 18.dp, end = 20.dp, bottom = 22.dp),
        Arrangement.spacedBy(8.dp),
    ) {
        CompositionLocalProvider(LocalPalette provides LightPalette) { content() }
    }

/** 一句理由前面带加号或减号：支持用蓝，反对用红。 */
@Composable
fun ReasonLine(text: String, supports: Boolean, modifier: Modifier = Modifier) {
    val tone = if (supports) Look.colors.confirmed else Look.colors.urgent
    Row(modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
        Text(if (supports) "+" else "−", color = tone.strong, style = Look.text.titleSmall)
        Text(text, Modifier.weight(1f), color = Look.colors.inkSoft, style = Look.text.bodyMedium)
    }
}

/** 对方的原话，左边一道竖线，和我们自己的说明区分开。 */
@Composable
fun Quote(text: String, modifier: Modifier = Modifier, tone: Tone = Look.colors.pending) =
    Text(
        "「$text」",
        modifier
            .fillMaxWidth()
            .background(tone.soft, Look.shapes.small)
            .drawBehind { drawRect(tone.strong, Offset.Zero, Size(3.dp.toPx(), size.height)) }
            .padding(start = 14.dp, top = 10.dp, end = 12.dp, bottom = 10.dp),
        color = tone.text,
        maxLines = 8,
        overflow = TextOverflow.Ellipsis,
        style = Look.text.bodyMedium,
    )

/** 单选的一组小按钮。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun <T> Choices(options: List<T>, selected: T?, label: (T) -> String, modifier: Modifier = Modifier, onSelect: (T) -> Unit) =
    FlowRow(modifier.selectableGroup(), Arrangement.spacedBy(8.dp), Arrangement.spacedBy(8.dp)) {
        options.forEach { option ->
            Chip(label(option), option == selected, Modifier.selectable(option == selected, role = Role.RadioButton) { onSelect(option) })
        }
    }

/** 可以多选的一项。 */
@Composable
fun ToggleChip(text: String, checked: Boolean, modifier: Modifier = Modifier, onChange: (Boolean) -> Unit) =
    Chip(text, checked, modifier.toggleable(checked, role = Role.Checkbox, onValueChange = onChange), if (checked) R.drawable.ic_check else R.drawable.ic_add)

@Composable
private fun Chip(text: String, selected: Boolean, modifier: Modifier, @DrawableRes icon: Int? = null) {
    val colors = Look.colors
    val shape = CircleShape
    Row(
        Modifier
            .clip(shape)
            .then(modifier)
            .background(if (selected) colors.confirmed.soft else colors.card)
            .border(1.dp, if (selected) colors.confirmed.strong else colors.line, shape)
            .heightIn(min = 40.dp)
            .padding(horizontal = 14.dp, vertical = 8.dp),
        Arrangement.spacedBy(6.dp),
        Alignment.CenterVertically,
    ) {
        val ink = if (selected) colors.confirmed.text else colors.inkSoft
        icon?.let { Glyph(it, tint = ink, size = 16.dp) }
        Text(text, color = ink, style = Look.text.titleSmall)
    }
}

/** 一个开关，下面写清楚打开后会发生什么。 */
@Composable
fun SwitchRow(title: String, detail: String, checked: Boolean, modifier: Modifier = Modifier, onChange: (Boolean) -> Unit) =
    Row(
        modifier.fillMaxWidth().toggleable(checked, role = Role.Switch, onValueChange = onChange).padding(vertical = 8.dp),
        Arrangement.spacedBy(12.dp),
        Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), Arrangement.spacedBy(2.dp)) {
            Text(title, style = Look.text.titleMedium)
            Hint(detail)
        }
        Switch(checked, null, colors = SwitchDefaults.colors(checkedTrackColor = Look.colors.confirmed.strong, uncheckedTrackColor = Look.colors.sunk))
    }

@Composable
fun Field(value: String, label: String, modifier: Modifier = Modifier, hint: String? = null, singleLine: Boolean = true, onChange: (String) -> Unit) =
    OutlinedTextField(
        value,
        onChange,
        modifier.fillMaxWidth(),
        label = { Text(label) },
        supportingText = hint?.let { { Text(it) } },
        singleLine = singleLine,
        shape = Look.shapes.medium,
        textStyle = Look.text.bodyLarge,
        colors =
            OutlinedTextFieldDefaults.colors(
                unfocusedBorderColor = Look.colors.line,
                focusedBorderColor = Look.colors.confirmed.strong,
                unfocusedContainerColor = Look.colors.card,
                focusedContainerColor = Look.colors.card,
            ),
    )

/** 一行可以点的条目。 */
@Composable
fun LinkRow(@DrawableRes icon: Int, title: String, detail: String?, modifier: Modifier = Modifier, onClick: () -> Unit) =
    Surface(onClick, modifier.fillMaxWidth(), shape = Look.shapes.medium, color = Look.colors.card) {
        Row(Modifier.padding(horizontal = 14.dp, vertical = 12.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
            Glyph(icon, tint = Look.colors.inkSoft)
            Column(Modifier.weight(1f)) {
                Text(title, style = Look.text.titleMedium)
                detail?.let { Hint(it) }
            }
            Glyph(R.drawable.ic_forward, tint = Look.colors.inkFaint, size = 18.dp)
        }
    }

/** 圆点加文字，用在时间线和列表里。 */
@Composable
fun Dot(color: Color, modifier: Modifier = Modifier) = Box(modifier.size(8.dp).background(color, CircleShape))
