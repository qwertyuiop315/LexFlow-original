package com.lexflow.pocket.ui.parts

import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.ui.theme.Look
import com.lexflow.pocket.ui.theme.Tone

@Composable
fun Glyph(@DrawableRes icon: Int, modifier: Modifier = Modifier, tint: Color = Look.colors.ink, size: Dp = 22.dp, label: String? = null) =
    Icon(painterResource(icon), label, modifier.size(size), tint)

/** 只有图标的按钮，必须写清楚是做什么的，读屏软件会念出来。 */
@Composable
fun GlyphButton(@DrawableRes icon: Int, label: String, modifier: Modifier = Modifier, tint: Color = Look.colors.ink, onClick: () -> Unit) =
    IconButton(onClick, modifier) { Glyph(icon, tint = tint, label = label) }

@Composable
fun PrimaryButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, @DrawableRes icon: Int? = null, onClick: () -> Unit) =
    Button(
        onClick,
        modifier.defaultMinSize(minHeight = 48.dp),
        enabled,
        shape = Look.shapes.medium,
        colors = ButtonDefaults.buttonColors(containerColor = Look.colors.ink, contentColor = Look.colors.background),
        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 12.dp),
    ) {
        icon?.let { Glyph(it, Modifier.padding(end = 8.dp), Look.colors.background, 20.dp) }
        Text(text, style = Look.text.labelLarge)
    }

@Composable
fun SecondaryButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, @DrawableRes icon: Int? = null, onClick: () -> Unit) =
    OutlinedButton(
        onClick,
        modifier.defaultMinSize(minHeight = 48.dp),
        enabled,
        shape = Look.shapes.medium,
        border = BorderStroke(1.dp, Look.colors.line),
        colors = ButtonDefaults.outlinedButtonColors(containerColor = Look.colors.card, contentColor = Look.colors.ink),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
    ) {
        icon?.let { Glyph(it, Modifier.padding(end = 8.dp), size = 20.dp) }
        Text(text, style = Look.text.labelLarge)
    }

@Composable
fun PlainButton(text: String, modifier: Modifier = Modifier, color: Color = Look.colors.confirmed.text, onClick: () -> Unit) =
    TextButton(onClick, modifier.defaultMinSize(minHeight = 48.dp), contentPadding = PaddingValues(horizontal = 2.dp)) { Text(text, color = color, style = Look.text.labelLarge) }

/** 普通卡片。给了 [onClick] 才能点。 */
@Composable
fun Card(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, color: Color = Look.colors.card, padding: Dp = 16.dp, content: @Composable ColumnScope.() -> Unit) {
    val border = BorderStroke(1.dp, Look.colors.line).takeIf { color == Look.colors.card }
    val body: @Composable () -> Unit = { Column(Modifier.padding(padding), verticalArrangement = Arrangement.spacedBy(8.dp), content = content) }
    if (onClick == null) {
        Surface(modifier.fillMaxWidth(), Look.shapes.large, color, border = border, content = body)
    } else {
        Surface(onClick, modifier.fillMaxWidth(), shape = Look.shapes.large, color = color, border = border, content = body)
    }
}

@Composable
fun Tag(text: String, tone: Tone, modifier: Modifier = Modifier) =
    Text(
        text,
        modifier.background(tone.soft, CircleShape).padding(horizontal = 10.dp, vertical = 3.dp),
        color = tone.text,
        style = Look.text.labelMedium,
        maxLines = 1,
    )

/** 人名的第一个字做头像。 */
@Composable
fun Avatar(name: String, tone: Tone, size: Dp = 40.dp) =
    Box(Modifier.size(size).background(tone.soft, CircleShape), Alignment.Center) { Text(initial(name), color = tone.text, style = Look.text.titleMedium) }

/** 「房东李姐」显示「李」：先去掉身份，剩下的第一个字最好认。 */
internal fun initial(name: String): String = name.replace(Regex("^(?:房东|中介|老板|店长|客服|同学|室友|健身房|公司|兼职)"), "").ifEmpty { name }.take(1).ifEmpty { "？" }

@Composable
fun Section(title: String, modifier: Modifier = Modifier, trailing: @Composable RowScope.() -> Unit = {}, content: @Composable ColumnScope.() -> Unit) =
    Column(modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(title, Modifier.weight(1f).semantics { heading() }, style = Look.text.titleLarge)
            trailing()
        }
        content()
    }

/** 页面顶栏。 */
@Composable
fun TopBar(title: String, onBack: () -> Unit, actions: @Composable RowScope.() -> Unit = {}) =
    Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        GlyphButton(R.drawable.ic_back, "返回", onClick = onBack)
        Text(title, Modifier.weight(1f).semantics { heading() }, style = Look.text.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
        actions()
    }

@Composable
fun Hint(text: String, modifier: Modifier = Modifier, color: Color = Look.colors.inkFaint) = Text(text, modifier, color = color, style = Look.text.bodySmall)
