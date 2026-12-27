package com.lexflow.pocket.ui.parts

import android.graphics.BitmapFactory
import androidx.annotation.DrawableRes
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.ui.theme.Look
import com.lexflow.pocket.ui.theme.Tone
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** 颜色只说依据有多硬：蓝的能当场核对，黄的是线索，灰的没有依据。不用红绿表示真假，那样太像下结论。 */
@Composable
fun toneOf(verdict: Verdict): Tone =
    when (verdict) {
        Verdict.DECLARED, Verdict.CAPTURED -> Look.colors.confirmed
        Verdict.CLUES -> Look.colors.pending
        Verdict.NOTHING, Verdict.UNCLEAR -> Look.colors.idle
    }

@Composable
private fun toneOf(basis: Basis): Tone =
    when {
        basis == Basis.QUALITY -> Look.colors.idle
        basis.checkable -> Look.colors.confirmed
        else -> Look.colors.pending
    }

@DrawableRes
fun iconOf(media: Media?): Int =
    when (media) {
        Media.VIDEO -> R.drawable.ic_video
        Media.AUDIO -> R.drawable.ic_sound
        Media.TEXT, null -> R.drawable.ic_text
        Media.IMAGE -> R.drawable.ic_image
    }

/** 一眼看到的结论。 */
@Composable
fun VerdictPanel(verdict: Verdict, modifier: Modifier = Modifier, from: String? = null) {
    val tone = toneOf(verdict)
    Column(modifier.fillMaxWidth().background(tone.soft, Look.shapes.large).padding(horizontal = 20.dp, vertical = 18.dp), Arrangement.spacedBy(6.dp)) {
        from?.let { Text(it, color = tone.text, style = Look.text.labelMedium) }
        Text(verdict.label, Modifier.semantics { heading() }, color = tone.text, style = Look.text.headlineMedium)
        Text(verdict.meaning, color = tone.text, style = Look.text.bodyMedium)
    }
}

/**
 * 一张证据卡。收起时只看到了什么，展开后是能支持什么、不能判断什么和能逐条核对的细节。
 *
 * [adopted] 不为空时下面多一行，由用户定要不要写进文书。
 */
@Composable
fun EvidenceCardView(card: EvidenceCard, open: Boolean = false, adopted: Boolean? = null, onAdopt: (Boolean) -> Unit = {}) {
    var opened by rememberSaveable(card.id) { mutableStateOf(open) }
    Card(padding = 0.dp) {
        Column(
            Modifier.fillMaxWidth().clickable(role = Role.Button, onClickLabel = if (opened) "收起" else "展开") { opened = !opened }.padding(16.dp),
            Arrangement.spacedBy(8.dp),
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Tag(card.basis.label, toneOf(card.basis))
                Box(Modifier.weight(1f)) { if (card.basis != Basis.QUALITY) Hint(if (card.basis.checkable) "能当场核对" else "只当线索") }
                Glyph(R.drawable.ic_down, Modifier.rotate(if (opened) 180f else 0f), Look.colors.inkFaint, 18.dp)
            }
            Text(card.observation, style = Look.text.bodyLarge)
            AnimatedVisibility(opened) {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Explained("能支持什么", card.support)
                    Explained("不能判断什么", card.limit)
                    if (card.details.isNotEmpty()) Explained("细节", card.details.joinToString("\n"))
                }
            }
        }
        if (adopted != null) {
            Row(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) { ToggleChip("写进文书", adopted, onChange = onAdopt) }
        }
    }
}

@Composable
private fun Explained(label: String, text: String) =
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Hint(label, Modifier.width(78.dp))
        Text(text, Modifier.weight(1f), color = Look.colors.inkSoft, style = Look.text.bodyMedium)
    }

/** 小图。没有画面的内容显示图标。 */
@Composable
fun Thumb(picture: ImageBitmap?, media: Media?, size: Dp = 56.dp) =
    Box(Modifier.size(size).clip(Look.shapes.small).background(Look.colors.sunk), Alignment.Center) {
        if (picture == null) Glyph(iconOf(media), tint = Look.colors.inkSoft, size = size * 0.42f) else Image(picture, null, Modifier.size(size), contentScale = ContentScale.Crop)
    }

/** 从加密存档里解出小图来显示。 */
@Composable
fun StoredThumb(files: EvidenceFiles, digest: String?, media: Media?, size: Dp = 56.dp) {
    val picture by produceState<ImageBitmap?>(null, digest) { value = digest?.let { withContext(Dispatchers.IO) { runCatching { pictureOf(files.read(it)) }.getOrNull() } } }
    Thumb(picture, media, size)
}

fun pictureOf(content: ByteArray): ImageBitmap? = BitmapFactory.decodeByteArray(content, 0, content.size)?.asImageBitmap()
