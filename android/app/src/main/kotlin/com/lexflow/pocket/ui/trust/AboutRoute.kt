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
import com.lexflow.pocket.ui.model
import com.lexflow.pocket.ui.parts.Card
import com.lexflow.pocket.ui.parts.Hint
import com.lexflow.pocket.ui.parts.SecondaryButton
import com.lexflow.pocket.ui.parts.Section
import com.lexflow.pocket.ui.parts.TopBar
import com.lexflow.pocket.ui.theme.Look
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
            Text("先看清真假，再决定怎么办", style = Look.text.headlineMedium)
            Hint("LexFlow 帮你记住别人答应的事、把材料理清楚、把话写明白。它不是律师，给的是办事参考，不是法律意见；事情复杂或金额大，请打 12348 或找律师。")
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
                Hint("模型都在手机上运行。版面还原、找承诺、比办法、证据拼图、确认闸门这些是我们自己写的。")
            }
            speedCheck()
        }
    }
}

@Composable
private fun SpeedCheck(checked: SelfCheck?, checking: Boolean, onMeasure: () -> Unit) {
    Section("性能自检") {
        Hint("用自带的样例截图在这台手机上实测，结果只显示在这里")
        checked?.let { check ->
            fun typical(times: List<Long>) = "${times[times.size / 2]} 毫秒，最慢 ${times.last()} 毫秒"
            listOf(
                "手机" to "${check.phone}，${check.system}",
                "装载文字识别模型" to "${check.loading} 毫秒",
                "读一张截图（${check.picture}）" to typical(check.reading),
                "找出承诺" to typical(check.understanding),
                "查一次法条" to typical(check.searching),
                "占用内存" to "${size(check.memoryBytes)}，放掉模型后 ${size(check.restingBytes)}",
            ).forEach { (label, value) ->
                Row {
                    Hint(label, Modifier.weight(0.5f))
                    Text(value, Modifier.weight(0.5f), style = Look.text.bodyMedium)
                }
            }
        }
        SecondaryButton(if (checking) "正在测…" else "测一下", enabled = !checking, onClick = onMeasure)
    }
}
