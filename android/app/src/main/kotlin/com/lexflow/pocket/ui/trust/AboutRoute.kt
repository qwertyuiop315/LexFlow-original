package com.lexflow.pocket.ui.trust

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.Graph
import com.lexflow.pocket.desk.SelfCheck
import com.lexflow.pocket.handoff.ServerAddress
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.readable
import com.lexflow.pocket.platform.net.KnowledgeRefresh
import com.lexflow.pocket.platform.net.ServerException
import com.lexflow.pocket.platform.reading.ModelEntry
import com.lexflow.pocket.ui.Frame
import com.lexflow.pocket.ui.matter.Bullet
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look
import java.util.Locale
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

class AboutViewModel(private val graph: Graph) : ViewModel() {
    val checked = MutableStateFlow<SelfCheck?>(null)
    val checking = MutableStateFlow(false)
    val refreshed = MutableStateFlow<String?>(null)

    fun measure() {
        checking.value = true
        viewModelScope.launch {
            checked.value = SelfCheck.run(graph)
            checking.value = false
        }
    }

    fun refresh() {
        viewModelScope.launch {
            val server = graph.settings.current().server?.let(ServerAddress::parse)
            refreshed.value =
                if (server == null) {
                    "先在「隐私与授权」里填服务器地址"
                } else if (!server.encrypted) {
                    "更新法规库要用 https:// 开头的地址，免得路上被人换掉"
                } else {
                    try {
                        when (val result = graph.knowledge.refresh(server)) {
                            is KnowledgeRefresh.UpToDate -> "已经是最新的"
                            is KnowledgeRefresh.Updated -> "更新到了 ${result.version}"
                        }
                    } catch (failed: ServerException) {
                        failed.message
                    }
                }
        }
    }
}

@Composable
fun AboutRoute(frame: Frame) {
    val model = model { AboutViewModel(frame.graph) }
    val checked by model.checked.collectAsStateWithLifecycle()
    val checking by model.checking.collectAsStateWithLifecycle()
    val refreshed by model.refreshed.collectAsStateWithLifecycle()
    AboutScreen(frame.graph.desk.pack, frame.graph.reader.models, refreshed, frame::back, model::refresh) { SpeedCheck(checked, checking, model::measure) }
}

/** 关于：能帮什么、不能替代什么、法规从哪来、用了哪些开源模型。 */
@Composable
fun AboutScreen(pack: KnowledgePack, models: List<ModelEntry>, refreshed: String?, onBack: () -> Unit, onRefresh: () -> Unit, speedCheck: @Composable () -> Unit) {
    var allLaws by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        TopBar("关于 LexFlow", onBack)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 40.dp), Arrangement.spacedBy(22.dp)) {
            Text("先看依据，再决定怎么办", style = Look.text.headlineMedium)
            Hint("LexFlow 帮你看内容是不是 AI 做的，讲清依据和局限，再告诉你法律上怎么看、能怎么办、话怎么写。它不是司法鉴定，也不是律师；事情复杂或金额大，请打 12348 或找律师。")
            Section("它看得出什么，看不出什么") {
                Card {
                    listOf(
                        "文件里写着 AI 生成标识、带着签名凭证的，能当场核对",
                        "画面上写着「AI 生成」的，能认出来",
                        "看画面、看写法的模型只给线索，不给结论：近两年的工具做的，它常常认不出来",
                        "录音和视频里的普通话能写成字，用来找骗局的套路；声音是不是合成的，手机听不出来",
                        "没看出痕迹不等于是真的，应用里没有「这是真的」这一档",
                    ).forEach { Bullet(it) }
                }
            }
            Section("法规库") {
                Hint("版本 ${pack.version}，${pack.lawList.size} 部法规、${pack.articleCount} 条，核对于 ${readable(pack.checkedAt)}")
                (if (allLaws) pack.lawList else pack.lawList.take(3)).forEach { law -> Hint("${law.title}（${law.effectiveFrom} 起施行）") }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (!allLaws) SecondaryButton("看全部") { allLaws = true }
                    SecondaryButton("检查更新", onClick = onRefresh)
                }
                refreshed?.let { Hint(it) }
            }
            Section("用到的开源模型和字体") {
                models.distinctBy { it.source to it.purpose }.forEach { model ->
                    Card {
                        Text(model.purpose, style = Look.text.titleSmall)
                        Hint("${model.source} · ${model.license}")
                    }
                }
                Card {
                    Text("标题字体", style = Look.text.titleSmall)
                    Hint("思源宋体（Noto Serif SC） · SIL Open Font License 1.1")
                }
                Hint("模型都在手机上运行。读文件标识、验签名凭证、认话术、汇总结论、比办法、证据拼图、确认闸门这些是我们自己写的。")
            }
            speedCheck()
        }
    }
}

@Composable
private fun SpeedCheck(checked: SelfCheck?, checking: Boolean, onMeasure: () -> Unit) {
    Section("性能自检") {
        Hint("用自带的样例在这台手机上实测，每份看 ${SelfCheck.ROUNDS} 遍，结果只显示在这里")
        checked?.let { check ->
            Hint("${check.phone}，${check.system}")
            check.samples.forEach { sample ->
                Card {
                    Row {
                        Text(sample.name, Modifier.weight(1f), style = Look.text.titleSmall)
                        Text(seconds(sample.whole), style = Look.text.titleSmall)
                    }
                    sample.stages.forEach { (label, millis) -> Measured(label, seconds(millis)) }
                }
            }
            Card {
                Measured("查一次法条", seconds(check.searching))
                Measured("模型都装着时的内存", size(check.memoryBytes))
                Measured("放掉模型以后", size(check.restingBytes))
            }
        }
        SecondaryButton(if (checking) "正在测…" else "测一下", enabled = !checking, onClick = onMeasure)
    }
}

@Composable
private fun Measured(label: String, value: String) =
    Row {
        Hint(label, Modifier.weight(1f))
        Text(value, style = Look.text.bodyMedium)
    }

private fun seconds(millis: Long): String = if (millis < 1000) "$millis 毫秒" else String.format(Locale.ROOT, "%.1f 秒", millis / 1000.0)
