package com.lexflow.pocket.ui.home

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.check.Samples
import com.lexflow.pocket.desk.StepButton
import com.lexflow.pocket.desk.monthDay
import com.lexflow.pocket.desk.mostUrgent
import com.lexflow.pocket.desk.needsYou
import com.lexflow.pocket.desk.progressText
import com.lexflow.pocket.desk.stepText
import com.lexflow.pocket.desk.weekday
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.model.Day
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.ui.matter.StepNote
import com.lexflow.pocket.ui.matter.toneOf
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Glyph
import com.lexflow.pocket.ui.parts.GlyphButton
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.LinkRow
import com.lexflow.pocket.ui.parts.Pickers
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.StoredThumb
import com.lexflow.pocket.ui.parts.Tag
import com.lexflow.pocket.ui.theme.DarkPalette
import com.lexflow.pocket.ui.theme.LocalPalette
import com.lexflow.pocket.ui.theme.Look
import java.time.ZoneId

class HomeActions(
    val open: (matter: String) -> Unit,
    val press: (Assessment, StepButton) -> Unit,
    val laws: () -> Unit,
    val trust: () -> Unit,
)

/** 存着的事，和画它们要用到的。 */
class Shelf(val board: List<Assessment>, val today: Day, val files: EvidenceFiles)

/** 首页：先能送检，再看最该做的一件事，然后是在办的事和看过的内容。[shelf] 还没读出来时，送检照样能用。 */
@Composable
fun HomeScreen(shelf: Shelf?, pickers: Pickers, actions: HomeActions) {
    val board = shelf?.board.orEmpty()
    val byPhase = board.groupBy { it.matter.phase }
    val working = byPhase[Phase.WORKING].orEmpty().sortedBy { !it.needsYou }
    val looked = byPhase[Phase.LOOKED].orEmpty()
    val closed = byPhase[Phase.CLOSED].orEmpty()
    var allLooked by rememberSaveable { mutableStateOf(false) }
    var showClosed by rememberSaveable { mutableStateOf(false) }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 40.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { Masthead(shelf?.today, actions) }
        item { Ask(pickers) }
        if (shelf == null) return@LazyColumn
        val files = shelf.files
        if (board.isEmpty()) {
            item { TrySample(pickers) }
            item { FromElsewhere() }
        }
        board.mostUrgent()?.let { first ->
            item(key = "first") { StepNote(first.stepText(), heading = first.matter.title) { button -> actions.press(first, button) } }
        }
        group("在办的事", working, files, actions.open)
        group("看过的内容", if (allLooked) looked else looked.take(SHOWN), files, actions.open, looked.size)
        if (!allLooked && looked.size > SHOWN) item { PlainButton("看全部 ${looked.size} 份") { allLooked = true } }
        if (closed.isNotEmpty()) {
            item { PlainButton(if (showClosed) "收起了结的事" else "了结的 ${closed.size} 件", color = Look.colors.inkSoft) { showClosed = !showClosed } }
            if (showClosed) items(closed, { it.matter.id }) { MatterRow(it, files) { actions.open(it.matter.id) } }
        }
    }
}

private const val SHOWN = 5

@Composable
private fun Masthead(today: Day?, actions: HomeActions) =
    Row(Modifier.fillMaxWidth().padding(top = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("LexFlow", Modifier.semantics { heading() }, style = Look.text.headlineSmall)
            Hint(today?.run { "$monthValue 月 $dayOfMonth 日 ${weekday(this)}" }.orEmpty())
        }
        GlyphButton(R.drawable.ic_book, "查法条和案例", onClick = actions.laws)
        GlyphButton(R.drawable.ic_shield, "隐私与授权", onClick = actions.trust)
    }

/** 送检入口。深浅两套主题下都是深底，和下面的便签、列表分得开。 */
@Composable
private fun Ask(pickers: Pickers) =
    CompositionLocalProvider(LocalPalette provides DarkPalette) {
        Column(Modifier.fillMaxWidth().background(Look.colors.card, Look.shapes.extraLarge).padding(20.dp), Arrangement.spacedBy(16.dp)) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("这是 AI 做的吗？", Modifier.semantics { heading() }, color = Look.colors.ink, style = Look.text.displaySmall)
                Text("先看依据，再说法律上怎么看、你该怎么办", color = Look.colors.inkSoft, style = Look.text.bodyMedium)
            }
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Way(R.drawable.ic_image, "图片、视频", "从相册里选", Modifier.weight(1f), pickers.media)
                    Way(R.drawable.ic_sound, "录音、语音", "从文件里选", Modifier.weight(1f), pickers.sound)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Way(R.drawable.ic_text, "文字、链接", "粘贴进来", Modifier.weight(1f), pickers.words)
                    Way(R.drawable.ic_screen, "屏幕上的", "取几秒画面和声音", Modifier.weight(1f), pickers.screen)
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                Glyph(R.drawable.ic_shield, tint = Look.colors.confirmed.text, size = 16.dp)
                Hint("都在手机上看，不上传、不用注册", color = Look.colors.inkSoft)
            }
        }
    }

@Composable
private fun Way(@DrawableRes icon: Int, title: String, detail: String, modifier: Modifier, onClick: () -> Unit) =
    Surface(onClick, modifier, shape = Look.shapes.medium, color = Look.colors.sunk) {
        Column(Modifier.padding(14.dp), Arrangement.spacedBy(6.dp)) {
            Glyph(icon, tint = Look.colors.ink)
            Text(title, color = Look.colors.ink, style = Look.text.titleMedium)
            Hint(detail, color = Look.colors.inkSoft)
        }
    }

/** 第一次用、手边又没有可疑的内容，先拿自带的例子看看它会说什么。 */
@Composable
private fun TrySample(pickers: Pickers) =
    Card(padding = 20.dp) {
        Text("先拿个例子试试", style = Look.text.titleLarge)
        Samples.entries.forEach { sample -> LinkRow(sample.icon, sample.title, null) { pickers.sample(sample) } }
    }

/** 还没有记录时，说明在别的应用里怎么用。多数时候内容是在那里看到的。 */
@Composable
private fun FromElsewhere() =
    Card(padding = 20.dp) {
        Text("在别的应用里看到，不用先回来", style = Look.text.titleLarge)
        listOf(
            R.drawable.ic_share to "聊天、相册里的内容：点分享，选「看看是不是 AI」",
            R.drawable.ic_screen to "正在放的视频、直播：下拉快捷开关，点「看看这个」",
            R.drawable.ic_paste to "一段文字：长按选中，点「看看是不是 AI」",
        ).forEach { (icon, text) ->
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Glyph(icon, tint = Look.colors.confirmed.strong)
                Text(text, Modifier.weight(1f), style = Look.text.bodyMedium)
            }
        }
        AddTileButton()
    }

private fun LazyListScope.group(title: String, items: List<Assessment>, files: EvidenceFiles, open: (String) -> Unit, total: Int = items.size) {
    if (items.isEmpty()) return
    item(key = title) { Text("$title  $total", Modifier.padding(top = 10.dp).semantics { heading() }, style = Look.text.titleLarge) }
    items(items, { it.matter.id }) { MatterRow(it, files) { open(it.matter.id) } }
}

@Composable
private fun MatterRow(assessment: Assessment, files: EvidenceFiles, onClick: () -> Unit) {
    val matter = assessment.matter
    val first = matter.evidence.firstOrNull()
    Card(onClick = onClick, padding = 12.dp) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            StoredThumb(files, first?.preview, first?.inspection?.media, 52.dp)
            Column(Modifier.weight(1f)) {
                Text(matter.title, style = Look.text.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Hint(listOfNotNull(matter.counterpart, matter.updatedAt?.let { monthDay(it.atZone(ZoneId.systemDefault()).toLocalDate(), assessment.today) }).joinToString(" · "))
            }
            Tag(assessment.progressText(), toneOf(assessment))
        }
    }
}
