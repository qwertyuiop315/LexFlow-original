package com.lexflow.zuoshu.ui.trust

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS
import android.provider.Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.zuoshu.Graph
import com.lexflow.zuoshu.R
import com.lexflow.zuoshu.desk.toTheEnd
import com.lexflow.zuoshu.entry.MessageWatcher
import com.lexflow.zuoshu.entry.ScreenshotWatch
import com.lexflow.zuoshu.entry.ScreenshotWatch.Access
import com.lexflow.zuoshu.handoff.ServerAddress
import com.lexflow.zuoshu.platform.storage.Settings
import com.lexflow.zuoshu.ui.Frame
import com.lexflow.zuoshu.ui.Page
import com.lexflow.zuoshu.ui.model
import com.lexflow.zuoshu.ui.parts.Card
import com.lexflow.zuoshu.ui.parts.Field
import com.lexflow.zuoshu.ui.parts.Hint
import com.lexflow.zuoshu.ui.parts.LinkRow
import com.lexflow.zuoshu.ui.parts.PlainButton
import com.lexflow.zuoshu.ui.parts.Section
import com.lexflow.zuoshu.ui.parts.SwitchRow
import com.lexflow.zuoshu.ui.parts.TopBar
import com.lexflow.zuoshu.ui.theme.Look
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class TrustViewModel(private val graph: Graph) : ViewModel() {
    val settings: StateFlow<Settings> = graph.settings.settings.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), Settings())

    /** 核对存档后的结论。 */
    val checked = MutableStateFlow<String?>(null)

    fun update(change: (Settings) -> Settings) {
        viewModelScope.launch { graph.settings.update(change) }
    }

    /** 打开时记下现有的最后一张截图，只看以后新截的。 */
    fun watchScreenshots(on: Boolean) {
        viewModelScope.launch {
            val latest = if (on) withContext(Dispatchers.IO) { ScreenshotWatch.latest(graph.context) } else null
            graph.settings.update { it.copy(watchScreenshots = on, lastScreenshot = latest ?: it.lastScreenshot) }
        }
    }

    /** 逐条核对记录和原图有没有被动过。 */
    fun check() {
        viewModelScope.launch {
            val matters = graph.desk.matters()
            val broken = matters.filter { graph.store.firstBroken(it.id) != null || it.evidence.mapNotNull { item -> item.file }.any { file -> !graph.files.intact(file) } }
            val records = matters.sumOf { graph.desk.history(it.id).size }
            val files = matters.sumOf { it.evidence.count { item -> item.file != null } }
            checked.value = if (broken.isEmpty()) "核对了 $records 条记录和 $files 份材料，都和当初存的一样" else "「${broken.joinToString("、") { it.title }}」的存档对不上，可能损坏了"
        }
    }

    fun erase(then: () -> Unit) {
        viewModelScope.launch {
            toTheEnd { graph.eraseEverything() }
            then()
        }
    }
}

class TrustActions(
    val back: () -> Unit,
    val update: ((Settings) -> Settings) -> Unit,
    val watchScreenshots: (Boolean) -> Unit,
    val watchNotifications: (Boolean) -> Unit,
    val check: () -> Unit,
    val ledger: () -> Unit,
    val about: () -> Unit,
    val feedback: () -> Unit,
    val erase: () -> Unit,
)

@Composable
fun TrustRoute(frame: Frame) {
    val context = LocalContext.current
    val model = model { TrustViewModel(frame.graph) }
    val settings by model.settings.collectAsStateWithLifecycle()
    val checked by model.checked.collectAsStateWithLifecycle()
    var listening by rememberSaveable { mutableStateOf(MessageWatcher.allowed(context)) }
    // 想打开「截图后提醒」却没给全照片权限时，记下给到了哪一步。
    var photos by rememberSaveable { mutableStateOf<Access?>(null) }
    fun settlePhotos() {
        photos = ScreenshotWatch.access(context).takeIf { it != Access.ALL }
        if (photos == null) model.watchScreenshots(true)
    }
    LifecycleResumeEffect(Unit) {
        listening = MessageWatcher.allowed(context)
        // 从系统设置里把权限给全了，回来就接着打开。
        if (photos != null && ScreenshotWatch.access(context) == Access.ALL) settlePhotos()
        onPauseOrDispose {}
    }
    val allowImages = rememberLauncherForActivityResult(RequestMultiplePermissions()) { settlePhotos() }
    TrustScreen(
        settings,
        listening,
        photos,
        checked,
        TrustActions(
            back = frame::back,
            update = model::update,
            watchScreenshots = { on ->
                when {
                    !on || ScreenshotWatch.access(context) == Access.ALL -> model.watchScreenshots(on)
                    photos == null -> allowImages.launch(ScreenshotWatch.permissions())
                    else -> context.startActivity(appSettings(context))
                }
            },
            watchNotifications = { on ->
                model.update { it.copy(watchNotifications = on) }
                // 这项权限只能在系统设置里给，把人带过去。
                if (on && !listening) context.startActivity(Intent(ACTION_NOTIFICATION_LISTENER_SETTINGS))
            },
            check = model::check,
            ledger = { frame.go(Page.Ledger) },
            about = { frame.go(Page.About) },
            feedback = { frame.go(Page.Feedback) },
            erase = { model.erase(frame::back) },
        ),
    )
}

private fun appSettings(context: Context) = Intent(ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))

private fun screenshotDetail(photos: Access?): String =
    when (photos) {
        Access.SOME -> "你只允许了部分照片，看不到新截的图。再点一次去系统设置，把照片改成全部允许"
        Access.NONE -> "没有照片权限，看不到新截的图。再点一次去系统设置里允许"
        else -> "截了聊天图，就看看里面有没有人答应你什么，有才提醒。需要允许查看全部照片"
    }

/** 隐私与授权：哪些功能开着、什么内容离开过手机、怎么全部删掉。 */
@Composable
fun TrustScreen(settings: Settings, listening: Boolean, photos: Access?, checked: String?, actions: TrustActions) {
    var erasing by rememberSaveable { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        TopBar("隐私与授权", actions.back)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 40.dp), Arrangement.spacedBy(22.dp)) {
            Card(color = Look.colors.confirmed.soft) {
                Text("你的内容只在这台手机上", color = Look.colors.confirmed.text, style = Look.text.titleLarge)
                Text("认字、找承诺、比办法、写稿子都在手机里完成。存盘前用系统密钥库里的钥匙加密，不需要注册账号。", color = Look.colors.confirmed.text, style = Look.text.bodyMedium)
            }
            Section("主动帮忙（默认都关着）") {
                SwitchRow("截图后提醒我留底", screenshotDetail(photos), settings.watchScreenshots, onChange = actions.watchScreenshots)
                SwitchRow(
                    "留意到账和回复",
                    if (settings.watchNotifications && !listening) "还差一步：在系统设置里允许「作数」读取通知" else "通知里出现对得上的到账或等着的人，就提醒你。看过就丢，不保存",
                    settings.watchNotifications,
                    onChange = actions.watchNotifications,
                )
                SwitchRow("请云端润色稿子", "每次都会先给你看要发出去的内容，称呼和号码换成代号。需要先填服务器地址", settings.cloudAssist) { on -> actions.update { it.copy(cloudAssist = on) } }
                if (settings.cloudAssist) ServerField(settings, actions)
            }
            Section("离开过手机的内容") {
                LinkRow(R.drawable.ic_share, "对外账本", "发过什么、给了谁、用了多少流量", onClick = actions.ledger)
                LinkRow(R.drawable.ic_shield, "核对存档", checked ?: "看看记录和原图有没有被动过", onClick = actions.check)
            }
            Section("写稿时用的信息") {
                Hint("只填进你自己的稿子里，不填就在稿子上留空")
                Field(settings.name.orEmpty(), "你的名字") { text -> actions.update { it.copy(name = text.ifBlank { null }) } }
                Field(settings.contact.orEmpty(), "联系电话") { text -> actions.update { it.copy(contact = text.ifBlank { null }) } }
                Field(settings.address.orEmpty(), "你现在的住址", hint = "起诉状、申请书这类文书要写") { text -> actions.update { it.copy(address = text.ifBlank { null }) } }
            }
            Section("其他") {
                LinkRow(R.drawable.ic_pen, "试用反馈", "说说哪里好用、哪里卡住了", onClick = actions.feedback)
                LinkRow(R.drawable.ic_book, "关于作数", "法规来源、用到的开源模型、性能自检", onClick = actions.about)
                PlainButton("删除手机上的全部内容", color = Look.colors.urgent.text) { erasing = true }
            }
        }
    }
    if (erasing) {
        AlertDialog(
            onDismissRequest = { erasing = false },
            containerColor = Look.colors.card,
            title = { Text("全部删除？", style = Look.text.titleLarge) },
            text = { Text("所有事项、原图、设置和对外账本都会删掉，找不回来。", style = Look.text.bodyMedium) },
            confirmButton = {
                PlainButton("全部删除", color = Look.colors.urgent.text) {
                    erasing = false
                    actions.erase()
                }
            },
            dismissButton = { PlainButton("留着") { erasing = false } },
        )
    }
}

@Composable
private fun ServerField(settings: Settings, actions: TrustActions) {
    var text by rememberSaveable { mutableStateOf(settings.server.orEmpty()) }
    val hint = if (text.isBlank() || ServerAddress.parse(text) != null) "自己或帮手的 LexFlow 服务器" else "公网地址要以 https:// 开头"
    Field(text, "服务器地址", hint = hint) { value ->
        text = value
        val address = ServerAddress.parse(value)
        if (address != null || value.isBlank()) actions.update { it.copy(server = address?.url) }
    }
}
