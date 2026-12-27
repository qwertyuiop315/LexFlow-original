package com.lexflow.pocket.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineBreak
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.lexflow.pocket.R

private val Corners = Shapes(small = RoundedCornerShape(10.dp), medium = RoundedCornerShape(14.dp), large = RoundedCornerShape(20.dp), extraLarge = RoundedCornerShape(26.dp))

private fun style(size: Int, line: Int, weight: FontWeight = FontWeight.Normal) =
    TextStyle(fontWeight = weight, fontSize = size.sp, lineHeight = line.sp, lineBreak = LineBreak.Paragraph)

/** 思源宋体，随安装包自带，见 android/scripts/build_title_font.py。 */
private val Serif = FontFamily(Font(R.font.title, FontWeight.Bold))

private fun title(size: Int, line: Int) =
    TextStyle(fontFamily = Serif, fontWeight = FontWeight.Bold, fontSize = size.sp, lineHeight = line.sp, lineBreak = LineBreak.Heading)

/** 标题用衬线字，正文用系统字体。 */
private val Letters =
    Typography(
        displaySmall = title(32, 42),
        headlineMedium = title(25, 35),
        headlineSmall = title(21, 31),
        titleLarge = title(19, 28),
        titleMedium = style(16, 24, FontWeight.SemiBold),
        titleSmall = style(14, 21, FontWeight.SemiBold),
        bodyLarge = style(16, 26),
        bodyMedium = style(14, 22),
        bodySmall = style(13, 20),
        labelLarge = style(15, 22, FontWeight.SemiBold),
        labelMedium = style(12, 18, FontWeight.Medium),
        labelSmall = style(11, 16, FontWeight.Medium),
    )

private fun Palette.scheme() =
    (if (dark) darkColorScheme() else lightColorScheme()).copy(
        primary = confirmed.strong,
        onPrimary = if (dark) background else card,
        primaryContainer = confirmed.soft,
        onPrimaryContainer = confirmed.text,
        background = background,
        onBackground = ink,
        surface = card,
        onSurface = ink,
        surfaceVariant = sunk,
        onSurfaceVariant = inkSoft,
        surfaceContainer = card,
        surfaceContainerHigh = card,
        surfaceContainerHighest = sunk,
        surfaceContainerLow = card,
        outline = line,
        outlineVariant = line,
        error = urgent.strong,
    )

@Composable
fun PocketTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    val palette = if (dark) DarkPalette else LightPalette
    MaterialTheme(palette.scheme(), Corners, Letters) {
        // 文字没放在卡片里时，组件库默认用黑色，深色模式下会看不见。
        CompositionLocalProvider(LocalPalette provides palette, LocalContentColor provides palette.ink, content = content)
    }
}

/** 取当前主题的颜色和字体。 */
object Look {
    val colors: Palette @Composable @ReadOnlyComposable get() = LocalPalette.current
    val text: Typography @Composable @ReadOnlyComposable get() = MaterialTheme.typography
    val shapes: Shapes @Composable @ReadOnlyComposable get() = MaterialTheme.shapes
}
