package com.lexflow.pocket.ui.trust

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.lexflow.pocket.platform.storage.OutboundEntry
import com.lexflow.pocket.platform.storage.TrafficRow
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.Tag
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look
import java.time.ZoneId
import java.util.Locale

@Composable
fun LedgerRoute(frame: Frame) {
    val entries by frame.graph.ledger.entries.collectAsStateWithLifecycle(null)
    val traffic by frame.graph.ledger.traffic.collectAsStateWithLifecycle(emptyList())
    entries?.let { LedgerScreen(it, traffic, frame::back) }
}

/** 对外账本：每一份离开手机的内容都原样留底，流量按用途列清楚。 */
@Composable
fun LedgerScreen(entries: List<OutboundEntry>, traffic: List<TrafficRow>, onBack: () -> Unit) {
    Column(Modifier.fillMaxSize()) {
        TopBar("对外账本", onBack)
        LazyColumn(contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 40.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (traffic.isNotEmpty()) item { Section("联网用了多少") { traffic.groupBy { it.purpose }.forEach { (purpose, rows) -> TrafficCard(purpose, rows) } } }
            item { Hint(if (entries.isEmpty()) "还没有任何内容离开过这台手机" else "一共 ${entries.size} 次，都是你确认过的") }
            items(entries) { EntryCard(it) }
        }
    }
}

@Composable
private fun TrafficCard(purpose: String, rows: List<TrafficRow>) =
    Card(color = Look.colors.sunk) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(purpose, style = Look.text.titleSmall)
                Hint("${rows.size} 次，发出 ${size(rows.sumOf { it.sent })}，收到 ${size(rows.sumOf { it.received })}")
            }
            val failed = rows.count { !it.succeeded }
            if (failed > 0) Tag("$failed 次没成功", Look.colors.pending)
        }
    }

@Composable
private fun EntryCard(entry: OutboundEntry) {
    var open by rememberSaveable { mutableStateOf(false) }
    val at = entry.at.atZone(ZoneId.systemDefault())
    Card(onClick = { open = !open }) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(entry.action, Modifier.weight(1f), style = Look.text.titleMedium)
            Hint(String.format(Locale.ROOT, "%d 月 %d 日 %02d:%02d", at.monthValue, at.dayOfMonth, at.hour, at.minute))
        }
        Hint(entry.destination)
        Text(entry.content, maxLines = if (open) Int.MAX_VALUE else 2, overflow = TextOverflow.Ellipsis, color = Look.colors.inkSoft, style = Look.text.bodyMedium)
    }
}

internal fun size(bytes: Long): String =
    when {
        bytes < 1024 -> "$bytes B"
        bytes < 1024 * 1024 -> String.format(Locale.ROOT, "%.1f KB", bytes / 1024.0)
        else -> String.format(Locale.ROOT, "%.1f MB", bytes / 1024.0 / 1024.0)
    }
