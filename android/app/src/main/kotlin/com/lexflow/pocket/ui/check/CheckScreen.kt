package com.lexflow.pocket.ui.check

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.lexflow.pocket.R
import com.lexflow.pocket.check.CheckItem
import com.lexflow.pocket.check.CheckView
import com.lexflow.pocket.check.Following
import com.lexflow.pocket.check.Keeper
import com.lexflow.pocket.check.Saved
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterGuess
import com.lexflow.pocket.model.Alarm
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.PloySign
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.alarm
import com.lexflow.pocket.model.claimsBadge
import com.lexflow.pocket.model.isRisky
import com.lexflow.pocket.platform.inspect.Examined
import com.lexflow.pocket.platform.inspect.Specimen
import com.lexflow.pocket.platform.inspect.Step
import com.lexflow.pocket.platform.inspect.StepState
import com.lexflow.pocket.ui.matter.ChangeList
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Choices
import com.lexflow.pocket.ui.parts.EvidenceCardView
import com.lexflow.pocket.ui.parts.Field
import com.lexflow.pocket.ui.parts.Glyph
import com.lexflow.pocket.ui.parts.GlyphButton
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.PlainButton
import com.lexflow.pocket.ui.parts.PrimaryButton
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.Thumb
import com.lexflow.pocket.ui.parts.ToggleChip
import com.lexflow.pocket.ui.parts.VerdictPanel
import com.lexflow.pocket.ui.parts.pictureOf
import com.lexflow.pocket.ui.theme.Look
import com.lexflow.pocket.ui.theme.Tone
import com.lexflow.pocket.ui.trust.size

class CheckActions(
    val close: () -> Unit,
    val show: (Int) -> Unit,
    val heard: (Ploy, Boolean) -> Unit,
    /** 改听写的错字。 */
    val correct: (String) -> Unit,
    val pursue: (Playbook) -> Unit,
    val follow: (Matter) -> Unit,
    val edit: (Following?) -> Unit,
    val attach: () -> Unit,
    /** 做一张能发给家人的核验卡。 */
    val tell: (Examined) -> Unit,
    /** 打反诈专线。 */
    val hotline: () -> Unit,
    val open: (matter: String) -> Unit,
)

/** 送检浮层。上面留出一截，能看到原来的应用。 */
@Composable
fun CheckScreen(view: CheckView, pack: () -> KnowledgePack, actions: CheckActions) {
    var choosing by rememberSaveable { mutableStateOf(false) }
    Box(Modifier.fillMaxSize(), Alignment.BottomCenter) {
        // 点背景关掉。它和面板并排放，不套在外面：套在外面，读屏会把整个面板当成一个按钮，一口气念完。
        Box(Modifier.matchParentSize().background(Color.Black.copy(alpha = 0.32f)).clickable(remember { MutableInteractionSource() }, indication = null, onClickLabel = "关闭", onClick = actions.close))
        Surface(
            Modifier.fillMaxWidth().widthIn(max = 640.dp),
            RoundedCornerShape(topStart = 26.dp, topEnd = 26.dp),
            Look.colors.background,
        ) {
            Column(Modifier.heightIn(max = maxSheetHeight()).navigationBarsPadding().imePadding().animateContentSize()) {
                val following = view.following
                val saved = view.saved
                val current = view.current
                when {
                    saved != null -> SavedView(saved, actions)
                    view.problem != null -> Failed(view.problem, actions.close)
                    following != null -> FollowView(following, view.saving, pack(), actions)
                    choosing -> SituationView(view, pack(), actions) { choosing = false }
                    current != null -> ItemView(view, current, actions) { choosing = true }
                    else -> SheetHeader("正在打开", actions.close)
                }
            }
        }
    }
}

@Composable
private fun maxSheetHeight() = with(LocalDensity.current) { (LocalWindowInfo.current.containerSize.height * 0.92f).toDp() }

@Composable
private fun SheetHeader(title: String, onClose: () -> Unit, onBack: (() -> Unit)? = null) =
    Row(Modifier.fillMaxWidth().padding(start = if (onBack == null) 20.dp else 6.dp, top = 14.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        onBack?.let { GlyphButton(R.drawable.ic_back, "返回", onClick = it) }
        Column(Modifier.weight(1f)) {
            Text(title, Modifier.semantics { heading() }, style = Look.text.headlineSmall)
            if (onBack == null) {
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Glyph(R.drawable.ic_shield, tint = Look.colors.confirmed.strong, size = 15.dp)
                    Hint("都在手机上看，没有联网")
                }
            }
        }
        GlyphButton(R.drawable.ic_close, "关闭", onClick = onClose)
    }

@Composable
private fun ColumnScope.Body(content: @Composable ColumnScope.() -> Unit) =
    Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 14.dp), Arrangement.spacedBy(14.dp), content = content)

/** 一份内容：看到哪一步了、结论、依据。 */
@Composable
private fun ColumnScope.ItemView(view: CheckView, item: CheckItem, actions: CheckActions, onChoose: () -> Unit) {
    val examined = item.examined
    SheetHeader(if (examined == null) "正在看" else "看完了", actions.close)
    Body {
        if (view.items.size > 1) Strip(view, actions.show)
        Subject(item.specimen, examined)
        when {
            item.problem != null -> Card(color = Look.colors.pending.soft) { Text(item.problem, color = Look.colors.pending.text, style = Look.text.bodyLarge) }
            examined == null -> Steps(item.steps)
            else -> Result(view, examined, actions)
        }
        if (examined != null) StepsDone(item.steps, examined.inspection.millis)
    }
    if (view.finished && view.examined.isNotEmpty()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(10.dp)) {
            examined?.let { SecondaryButton("发给家人", icon = R.drawable.ic_share) { actions.tell(it) } }
            PrimaryButton("看看该怎么办", Modifier.weight(1f), onClick = onChoose)
        }
    }
}

/** 一次送来好几份时，点小图切换。 */
@Composable
private fun Strip(view: CheckView, onShow: (Int) -> Unit) =
    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        itemsIndexed(view.items) { index, item ->
            val chosen = index == view.showing
            Box(
                Modifier
                    .clip(Look.shapes.small)
                    .border(2.dp, if (chosen) Look.colors.confirmed.strong else Color.Transparent, Look.shapes.small)
                    .clickable(onClickLabel = "看这一份") { onShow(index) }
                    .semantics { contentDescription = "第 ${index + 1} 份，${item.examined?.inspection?.verdict?.label ?: if (item.finished) "打不开" else "还没看完"}" }
                    .padding(3.dp),
            ) { Thumb(remember(item.examined) { item.examined?.preview?.let(::pictureOf) }, item.specimen.media, 48.dp) }
        }
    }

@Composable
private fun Subject(specimen: Specimen, examined: Examined?) =
    Row(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
        Thumb(remember(examined) { examined?.preview?.let(::pictureOf) }, specimen.media, 64.dp)
        Column(Modifier.weight(1f)) {
            Text(specimen.words?.lineSequence()?.firstOrNull(String::isNotBlank)?.trim() ?: "一${specimen.media.unit}${specimen.media.label}", maxLines = 2, style = Look.text.titleMedium)
            Hint(listOfNotNull(specimen.arrival.label, specimen.bytes.takeIf { it > 0 && specimen.sample == null }?.let(::size)).joinToString(" · "))
        }
    }

/** 逐条亮起来的步骤。每一步看到了什么都写出来，不只转圈。 */
@Composable
private fun Steps(steps: List<Step>) =
    Column(Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }, Arrangement.spacedBy(12.dp)) { steps.forEach { StepRow(it) } }

@Composable
private fun StepRow(step: Step) =
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.padding(top = 2.dp).size(20.dp), Alignment.Center) {
            when (step.state) {
                StepState.WAITING -> Box(Modifier.size(8.dp).background(Look.colors.idle.strong, CircleShape))
                StepState.WORKING -> CircularProgressIndicator(Modifier.size(18.dp), Look.colors.confirmed.strong, 2.dp)
                StepState.DONE -> Glyph(R.drawable.ic_check, tint = Look.colors.confirmed.strong, size = 18.dp)
                StepState.FAILED -> Glyph(R.drawable.ic_close, tint = Look.colors.pending.text, size = 18.dp)
            }
        }
        Column(Modifier.weight(1f)) {
            Text(step.stage.label, color = if (step.state == StepState.WAITING) Look.colors.inkFaint else Look.colors.ink, style = Look.text.titleSmall)
            step.note?.let { Hint(it) }
        }
    }

/** 看完以后收成一行，想核对的再点开。 */
@Composable
private fun StepsDone(steps: List<Step>, millis: Long) {
    var open by rememberSaveable { mutableStateOf(false) }
    PlainButton(if (open) "收起经过" else "看了 ${steps.size} 步，用了 ${"%.1f".format(millis / 1000.0)} 秒", color = Look.colors.inkSoft) { open = !open }
    if (open) Steps(steps)
}

@Composable
private fun Result(view: CheckView, examined: Examined, actions: CheckActions) {
    val inspection = examined.inspection
    val signs = inspection.signs + view.heard.map { PloySign(it, Keeper.HEARD) }
    when (alarm(signs)) {
        Alarm.STOP -> StopFirst(signs, actions.hotline)
        Alarm.CHECK -> CheckFirst(signs)
        Alarm.NONE -> Unit
    }
    VerdictPanel(inspection.verdict)
    Section("依据") { inspection.cards.forEachIndexed { index, card -> EvidenceCardView(card, open = index == 0) } }
    if (inspection.media == Media.VIDEO || inspection.media == Media.AUDIO) Heard(examined.spoken?.text.orEmpty(), view.heard, isRisky(signs), actions)
}

/** 像骗局时先拦一下。它排在鉴别结论前面，因为不管是不是 AI 做的，都不该先转钱。 */
@Composable
private fun StopFirst(signs: List<PloySign>, onHotline: () -> Unit) {
    val tone = Look.colors.urgent
    Card(color = tone.soft, padding = 18.dp) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            Glyph(R.drawable.ic_warning, tint = tone.strong, size = 26.dp)
            Text("先停一停，别转钱、别给验证码", Modifier.semantics { heading() }, color = tone.text, style = Look.text.titleLarge)
        }
        Text("不管是不是 AI 做的，这几处都像骗局的套路：", color = tone.text, style = Look.text.bodyMedium)
        Signs(signs, tone)
        Text(
            if (claimsBadge(signs)) {
                "公安、检察院、法院不会在微信、QQ 上办案，也没有「安全账户」。挂断以后，自己拨 110 核实。"
            } else {
                "用你手机里本来就存着的号码打给本人，问一件只有你们知道的事。对方催得越急，越要先核实。"
            },
            color = tone.text,
            style = Look.text.bodyMedium,
        )
        SecondaryButton("拨 96110 问一问", icon = R.drawable.ic_phone, onClick = onHotline)
    }
}

/** 说不准是不是骗局，但照做之前该核实一下。用黄色，不拦。 */
@Composable
private fun CheckFirst(signs: List<PloySign>) {
    val tone = Look.colors.pending
    Card(color = tone.soft, padding = 18.dp) {
        Text("照做之前，先核实一下", Modifier.semantics { heading() }, color = tone.text, style = Look.text.titleMedium)
        Signs(signs, tone)
        Text(
            if (signs.any { it.ploy == Ploy.AUTHORITY }) "别用对方给的电话和链接。自己去官网或订单里找电话，打过去问。" else "先用本来就存着的号码打个电话，确认是本人在说话。",
            color = tone.text,
            style = Look.text.bodyMedium,
        )
    }
}

/** 哪种套路，是在哪句话里看到的。 */
@Composable
private fun Signs(signs: List<PloySign>, tone: Tone) =
    signs.distinctBy { it.ploy }.take(MOST_SIGNS).forEach { sign ->
        Text(if (sign.quote == Keeper.HEARD) "· ${sign.ploy.label}" else "· ${sign.ploy.label}：「${sign.quote}」", color = tone.text, style = Look.text.bodyMedium)
    }

private const val MOST_SIGNS = 4

/** 手机会听错、听漏，请用户改过来、补上。这里离页面顶上的提醒远，[risky] 时在手边再说一句。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Heard(words: String, heard: Set<Ploy>, risky: Boolean, actions: CheckActions) {
    Section("里面说了什么？") { Field(words, "听写出来的话", hint = "这是手机听写的，可能有错字。放一遍听听，不对就直接改", singleLine = false, onChange = actions.correct) }
    Section("有没有让你做这些？") {
        if (risky) {
            Text("这些话像骗局。先别转钱，页面最上面写了怎么核实", Modifier.semantics { liveRegion = LiveRegionMode.Polite }, color = Look.colors.urgent.text, style = Look.text.titleSmall)
        }
        Hint("手机没找出来，你听到了的，点一下")
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            ASKED.forEach { ploy -> ToggleChip(ploy.label, ploy in heard) { actions.heard(ploy, it) } }
        }
    }
}

private val ASKED = listOf(Ploy.MONEY, Ploy.SECRET, Ploy.HURRY, Ploy.HUSH, Ploy.NEW_CONTACT, Ploy.PROXY, Ploy.PROFIT, Ploy.ENDORSEMENT)

/** 同一份鉴别结果，放在不同的事里，分析和办法都不一样，所以先问清楚。 */
@Composable
private fun ColumnScope.SituationView(view: CheckView, pack: KnowledgePack, actions: CheckActions, onBack: () -> Unit) {
    SheetHeader("这件事和你有什么关系？", actions.close, onBack)
    Body {
        view.proposal?.continues?.let { Continues(it, actions.follow) }
        Situations(view.proposal?.situations ?: pack.playbooks, enabled = !view.saving, actions.pursue)
    }
}

@Composable
private fun Continues(guess: MatterGuess, onFollow: (Matter) -> Unit) =
    Card(onClick = { onFollow(guess.matter) }, color = Look.colors.confirmed.soft) {
        Text("接着「${guess.matter.title}」往下办", color = Look.colors.confirmed.text, style = Look.text.titleMedium)
        Text(guess.reasons.joinToString("，"), color = Look.colors.confirmed.text, style = Look.text.bodyMedium)
    }

/** 处境列表，浮层和事项页共用。 */
@Composable
fun ColumnScope.Situations(playbooks: List<Playbook>, enabled: Boolean = true, onChoose: (Playbook) -> Unit) =
    playbooks.forEach { playbook ->
        Card(onClick = { if (enabled) onChoose(playbook) }) {
            Text(playbook.title, style = Look.text.titleMedium)
            Hint(playbook.summary)
        }
    }

/** 接着一件在办的事：对方回话了，还是补一份材料。 */
@Composable
private fun ColumnScope.FollowView(following: Following, saving: Boolean, pack: KnowledgePack, actions: CheckActions) {
    val matter = following.matter
    val other = matter.counterpart ?: matter.playbook?.let(pack::playbook)?.counterparty ?: "对方"
    SheetHeader("接着「${matter.title}」", actions.close, onBack = null)
    Body {
        if (matter.playbook != null) Choices(listOf(true, false), following.asReply, { if (it) "${other}回话了" else "补一份材料" }) { actions.edit(following.copy(asReply = it)) }
        if (following.asReply) {
            Field(following.text, "${other}怎么说的", singleLine = false) { actions.edit(following.copy(text = it)) }
            Section("这话是什么意思？") {
                Choices(Stance.entries, following.stance, Stance::label) { actions.edit(following.copy(stance = it)) }
                following.guess?.let { Hint("看出来的理由：${it.reasons.joinToString("；")}。不对就改一下") }
            }
        } else {
            Hint("会加密存进这件事的材料里，并按内容放到要证明的那一格")
        }
    }
    PrimaryButton(if (saving) "正在存…" else "记下来", Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp), !saving && (!following.asReply || following.text.isNotBlank()), onClick = actions.attach)
}

@Composable
private fun ColumnScope.SavedView(saved: Saved, actions: CheckActions) {
    SheetHeader("「${saved.title}」记下了", actions.close)
    Body {
        if (saved.changes.isNotEmpty()) {
            Text("因为这次的新情况，这些跟着变了", Modifier.semantics { liveRegion = LiveRegionMode.Polite }, style = Look.text.titleSmall)
            ChangeList(saved.changes)
        } else {
            Hint("原文件、指纹和鉴别结果都加密存在手机里，随时可以打开看")
        }
    }
    Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(10.dp)) {
        SecondaryButton("回到刚才", onClick = actions.close)
        PrimaryButton("看下一步", Modifier.weight(1f)) { actions.open(saved.matter) }
    }
}

@Composable
private fun ColumnScope.Failed(message: String, onClose: () -> Unit) {
    SheetHeader("没有看成", onClose)
    Body { Text(message, style = Look.text.bodyLarge) }
    PrimaryButton("知道了", Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp), onClick = onClose)
}
