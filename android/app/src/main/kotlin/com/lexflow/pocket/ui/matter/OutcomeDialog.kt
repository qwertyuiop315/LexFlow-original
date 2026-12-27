package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.ui.parts.Field
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.theme.Look

/** 点了「已兑现」之后问清楚：全收到了，还是只收到一部分。 */
@Composable
fun OutcomeDialog(assessment: Assessment, runner: StepRunner) {
    val outstanding = assessment.matter.outstanding ?: return
    var partly by rememberSaveable { mutableStateOf(false) }
    var text by rememberSaveable { mutableStateOf("") }
    val amount = text.toBigDecimalOrNull()?.takeIf { it.signum() > 0 && it.scale() <= 2 }?.let(Money::yuan)?.takeIf { it < outstanding }
    AlertDialog(
        onDismissRequest = runner::dismiss,
        containerColor = Look.colors.card,
        title = { Text(if (partly) "收到了多少？" else "$outstanding 都收到了？", style = Look.text.titleLarge) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (partly) {
                    Field(text, "已经收到的（元）") { text = it }
                    Hint("剩下的继续帮你追着")
                } else {
                    Hint("先看一眼银行卡或零钱，确认到账再点")
                }
            }
        },
        confirmButton = {
            if (partly) PrimaryButton("记下来", enabled = amount != null) { amount?.let { runner.partly(assessment, it) } } else PrimaryButton("都收到了") { runner.kept(assessment) }
        },
        dismissButton = {
            if (partly) PlainButton("取消", onClick = runner::dismiss) else SecondaryButton("只收到一部分") { partly = true }
        },
    )
}
