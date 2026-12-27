package com.lexflow.pocket.ui.parts

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import com.lexflow.pocket.desk.shortDay
import com.lexflow.pocket.model.Day
import java.time.Instant
import java.time.ZoneOffset

/** 选日子。点开是日历，显示成「12 月 4 日（周五）」。 */
@Composable
fun DayField(day: Day?, label: String, today: Day, modifier: Modifier = Modifier, onChange: (Day?) -> Unit) {
    var open by rememberSaveable { mutableStateOf(false) }
    Box(modifier) {
        Field(day?.let { shortDay(it, today) }.orEmpty(), label, onChange = {})
        // 盖一层透明的点击区，不弹键盘，直接出日历。
        Box(Modifier.matchParentSize().clickable(role = Role.Button, onClickLabel = "选日子") { open = true })
    }
    if (open) {
        DayDialog(day, today, onDismiss = { open = false }) {
            open = false
            onChange(it)
        }
    }
}

/** [none] 是不选日子的那个按钮，点了 [onChoose] 收到空值。 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DayDialog(day: Day?, today: Day, onDismiss: () -> Unit, none: String = "没说哪天", onChoose: (Day?) -> Unit) {
    val state = rememberDatePickerState((day ?: today).atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli())
    DatePickerDialog(
        onDismissRequest = onDismiss,
        confirmButton = { PlainButton("就这天") { onChoose(state.selectedDateMillis?.let { Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate() }) } },
        dismissButton = { PlainButton(none) { onChoose(null) } },
    ) { DatePicker(state, Modifier.fillMaxWidth(), title = null, showModeToggle = false) }
}
