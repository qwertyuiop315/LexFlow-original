package com.lexflow.pocket.ui.capture

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.model.Box
import com.lexflow.pocket.ui.theme.Look

/** 截图里原话所在的那一条，圈出来给用户核对。 */
@Composable
fun Snippet(image: RgbImage, box: Box, modifier: Modifier = Modifier) {
    val margin = (image.width * MARGIN).toInt()
    val top = (box.top - margin).coerceAtLeast(0)
    val bottom = (box.bottom + margin).coerceAtMost(image.height)
    val strip =
        remember(image, box) {
            Bitmap.createBitmap(image.pixels, top * image.width, image.width, image.width, bottom - top, Bitmap.Config.ARGB_8888).asImageBitmap()
        }
    val mark = Look.colors.pending.strong
    Image(
        strip,
        "截图里的原话",
        modifier
            .fillMaxWidth()
            .clip(Look.shapes.medium)
            .border(1.dp, Look.colors.line, Look.shapes.medium)
            .drawWithContent {
                drawContent()
                val scale = size.width / image.width
                val pad = 6.dp.toPx()
                drawRoundRect(
                    mark,
                    Offset(box.left * scale - pad, (box.top - top) * scale - pad),
                    Size(box.width * scale + 2 * pad, box.height * scale + 2 * pad),
                    CornerRadius(10.dp.toPx()),
                    Stroke(3.dp.toPx()),
                )
            },
        contentScale = ContentScale.FillWidth,
    )
}

private const val MARGIN = 0.09f
