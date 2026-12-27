package com.lexflow.pocket.ui.matter

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.knowledge.FactField
import com.lexflow.pocket.knowledge.FactKind
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.DayDialog
import com.lexflow.pocket.ui.parts.Field
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.theme.Look
import java.math.BigDecimal

/** 对方怎么称呼，和别的事实放在一起填，但记在事项本身上。 */
internal val COUNTERPART = FactField("counterpart", "对方是谁", FactKind.TEXT, "写稿子、提要求时要写明是哪个账号、哪家店或者哪个人", "账号名、店名或者姓名")

/** 一条事实现在填的是什么，按类型写成好读的样子。 */
internal fun Matter.shown(fact: FactField): String? =
    when {
        fact == COUNTERPART -> counterpart
        fact.kind == FactKind.MONEY -> money(fact.id)?.toString()
        fact.kind == FactKind.DATE -> day(fact.id)?.let(::readable)
        else -> facts[fact.id]
    }

/** 写稿和算期限要用的事实，一行一条，没填的说明为什么要填。 */
@Composable
fun FactList(assessment: Assessment, onEdit: (FactField) -> Unit) =
    Card(padding = 6.dp) {
        (listOf(COUNTERPART) + assessment.playbook.facts).forEach { fact ->
            val value = assessment.matter.shown(fact)
            Row(
                Modifier.fillMaxWidth().clickable(role = Role.Button, onClickLabel = if (value == null) "填写" else "修改") { onEdit(fact) }.padding(horizontal = 10.dp, vertical = 10.dp),
                Arrangement.spacedBy(12.dp),
                Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(fact.label, style = Look.text.titleSmall)
                    if (value == null) Hint(fact.why) else Text(value, color = Look.colors.inkSoft, maxLines = 2, overflow = TextOverflow.Ellipsis, style = Look.text.bodyMedium)
                }
                Text(if (value == null) "填写" else "修改", color = Look.colors.confirmed.text, style = Look.text.labelLarge)
            }
        }
    }

/** 填一条事实。没填的地方稿子里会空着，不替用户编。 */
@Composable
fun FactDialog(fact: FactField, assessment: Assessment, onDismiss: () -> Unit, onSave: (MatterEvent) -> Unit) {
    val matter = assessment.matter
    if (fact.kind == FactKind.DATE) {
        DayDialog(matter.day(fact.id), assessment.today, onDismiss, none = "先不填") { day -> if (day == null) onDismiss() else onSave(MatterEvent.FactNoted(fact.id, day.toString())) }
        return
    }
    val before = if (fact == COUNTERPART) matter.counterpart else matter.facts[fact.id]
    var text by rememberSaveable(fact.id) { mutableStateOf(before.orEmpty()) }
    val value = text.trim().takeIf { it.isNotEmpty() && (fact.kind != FactKind.MONEY || amount(it) != null) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Look.colors.card,
        title = { Text(fact.label, style = Look.text.titleLarge) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Field(text, if (fact.kind == FactKind.MONEY) "多少元" else fact.hint ?: fact.label, singleLine = fact.kind != FactKind.TEXT) { text = it }
                Hint(fact.why)
            }
        },
        confirmButton = {
            PrimaryButton("记下来", enabled = value != null) { onSave(if (fact == COUNTERPART) MatterEvent.CounterpartNamed(value.orEmpty()) else MatterEvent.FactNoted(fact.id, value.orEmpty())) }
        },
        dismissButton = { PlainButton("取消", color = Look.colors.inkSoft, onClick = onDismiss) },
    )
}

private fun amount(text: String): BigDecimal? = text.toBigDecimalOrNull()?.takeIf { it.signum() > 0 && it.scale() <= 2 }
