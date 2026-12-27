package com.lexflow.pocket.entry

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.updateAll
import androidx.glance.background
import androidx.glance.color.ColorProvider
import androidx.glance.layout.Column
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import com.lexflow.pocket.MainActivity
import com.lexflow.pocket.desk.needsYou
import com.lexflow.pocket.desk.progressText
import com.lexflow.pocket.desk.stepText
import com.lexflow.pocket.graph
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.ui.theme.DarkPalette
import com.lexflow.pocket.ui.theme.LightPalette
import kotlinx.coroutines.flow.first

/** 桌面小组件：一张便签，写着现在最该做的一件事。 */
class NextStepWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val open = context.graph.desk.board.first().filter { it.matter.outcome == null }
        val first = open.firstOrNull { it.needsYou } ?: open.minByOrNull { it.matter.due ?: it.today.plusYears(1) }
        provideContent { Note(context, first, open.size) }
    }

    @Composable
    private fun Note(context: Context, first: Assessment?, count: Int) {
        val ink = ColorProvider(LightPalette.onNote, DarkPalette.onNote)
        val target = if (first == null) MainActivity.pick(context) else MainActivity.open(context, first.matter.id)
        Column(
            GlanceModifier.fillMaxSize().background(ColorProvider(LightPalette.note, DarkPalette.note)).cornerRadius(20.dp).padding(16.dp).clickable(actionStartActivity(target)),
        ) {
            if (first == null) {
                Text("没有等着兑现的事", style = TextStyle(ink, 16.sp, FontWeight.Bold))
                Spacer(GlanceModifier.height(4.dp))
                Text("谁答应了你什么，截个图留个底", style = TextStyle(ink, 13.sp))
            } else {
                Text("${first.matter.counterpart} · ${first.matter.title} · ${first.progressText()}", style = TextStyle(ink, 12.sp), maxLines = 1)
                Spacer(GlanceModifier.height(4.dp))
                Text(first.stepText().title, style = TextStyle(ink, 17.sp, FontWeight.Bold), maxLines = 3)
                if (count > 1) {
                    Spacer(GlanceModifier.height(6.dp))
                    Text("另外还有 ${count - 1} 件", style = TextStyle(ink, 12.sp))
                }
            }
        }
    }

    companion object {
        suspend fun refresh(context: Context) = NextStepWidget().updateAll(context)
    }
}

class NextStepWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = NextStepWidget()
}
