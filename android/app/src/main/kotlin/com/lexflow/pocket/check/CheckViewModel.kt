package com.lexflow.pocket.check

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.lexflow.pocket.PocketApp
import com.lexflow.pocket.desk.Usage
import com.lexflow.pocket.desk.toTheEnd
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.language.StanceJudgement
import com.lexflow.pocket.matter.Change
import com.lexflow.pocket.matter.Evidence
import com.lexflow.pocket.matter.Intake
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.Phase
import com.lexflow.pocket.matter.Proposal
import com.lexflow.pocket.matter.Reply
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.platform.inspect.Examined
import com.lexflow.pocket.platform.inspect.Specimen
import com.lexflow.pocket.platform.inspect.Step
import com.lexflow.pocket.semantics.ExampleStances
import java.io.IOException
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** 送来的一份内容看到哪了。 */
data class CheckItem(val specimen: Specimen, val steps: List<Step> = emptyList(), val examined: Examined? = null, val problem: String? = null) {
    val finished: Boolean get() = examined != null || problem != null
}

/** 接着某件在办的事：是对方回话了，还是补一份材料。 */
data class Following(val matter: Matter, val asReply: Boolean, val text: String, val stance: Stance, val guess: StanceJudgement?)

/** 已经存下了。[changes] 是这份内容带来的变化，[openNow] 表示用户要办这件事，直接打开它。 */
data class Saved(val matter: String, val title: String, val changes: List<Change>, val openNow: Boolean)

data class CheckView(
    val items: List<CheckItem> = emptyList(),
    val showing: Int = 0,
    /** 语音和视频里说了什么，手机会听错、听漏，用户听到的在这里补上。 */
    val heard: Set<Ploy> = emptySet(),
    val proposal: Proposal? = null,
    val following: Following? = null,
    val saving: Boolean = false,
    val saved: Saved? = null,
    /** 整个都打不开时的说明。 */
    val problem: String? = null,
) {
    val current: CheckItem? get() = items.getOrNull(showing)
    val examined: List<Examined> get() = items.mapNotNull { it.examined }
    val finished: Boolean get() = items.isNotEmpty() && items.all { it.finished }
}

class CheckViewModel(private val app: PocketApp) : ViewModel() {
    private val graph by app::graph
    private val state = MutableStateFlow(CheckView())
    val view: StateFlow<CheckView> = state.asStateFlow()
    val pack: KnowledgePack get() = graph.desk.pack

    private var incoming = Incoming()
    private var started = false

    fun start(incoming: Incoming) {
        if (started) return
        started = true
        this.incoming = incoming
        viewModelScope.launch {
            app.ready()
            if (incoming.sampled) graph.notifier.clearSampled()
            val specimens =
                try {
                    if (incoming.sampled) listOfNotNull(graph.takeSample()) else withContext(Dispatchers.IO) { incoming.specimens(graph.context) }
                } catch (unreadable: IOException) {
                    return@launch state.update { it.copy(problem = unreadable.message) }
                }
            if (specimens.isEmpty()) return@launch state.update { it.copy(problem = "没有收到能看的内容") }
            state.update { it.copy(items = specimens.map(::CheckItem)) }
            specimens.forEachIndexed { index, specimen -> examine(index, specimen) }
            propose()
        }
    }

    private suspend fun examine(index: Int, specimen: Specimen) {
        fun change(block: (CheckItem) -> CheckItem) = state.update { view -> view.copy(items = view.items.mapIndexed { at, item -> if (at == index) block(item) else item }) }
        try {
            val examined = graph.inspector.inspect(specimen) { steps -> change { it.copy(steps = steps) } }
            change { it.copy(examined = examined) }
            Usage.update(graph.notes) { it.checked((examined.inspection.millis / 1000).toInt()) }
        } catch (unreadable: IOException) {
            change { it.copy(problem = unreadable.message ?: "这份内容打不开") }
        }
    }

    /** 猜它是哪类事、是不是哪件老事的后续。只把选项排好，选哪个由用户定。 */
    private suspend fun propose() {
        val evidence = describe().minByOrNull { checkNotNull(it.inspection).verdict } ?: return
        val matters = graph.desk.matters()
        val pointed = matters.find { it.id == incoming.matter }
        if (pointed != null) return follow(pointed)
        val chat = state.value.examined.firstNotNullOfOrNull { it.screens?.stitched?.transcript?.title }
        val proposal = graph.reader.compare { Intake(pack, it).propose(evidence, chat, matters) }
        state.update { it.copy(proposal = proposal) }
    }

    fun show(index: Int) = state.update { it.copy(showing = index) }

    fun heard(ploy: Ploy, on: Boolean) = state.update { it.copy(heard = if (on) it.heard + ploy else it.heard - ploy) }

    /** 听写有错字，用户改好以后，提醒和材料都按改好的来。 */
    fun correct(words: String) =
        state.update { view -> view.copy(items = view.items.mapIndexed { index, item -> if (index == view.showing) item.copy(examined = item.examined?.corrected(words)) else item }) }

    fun follow(matter: Matter) {
        viewModelScope.launch {
            val words = state.value.examined.firstNotNullOfOrNull(Keeper::lastWords)
            val guess = words?.let { graph.reader.compare { likeness -> ExampleStances(likeness).judge(it) } }
            // 还没立事，或者看不出对方说了什么的，只当补材料。
            val asReply = guess != null && matter.phase == Phase.WORKING && incoming.into == null
            state.update { it.copy(following = Following(matter, asReply, words.orEmpty(), guess?.stance ?: Stance.INFORM, guess)) }
        }
    }

    fun edit(following: Following?) = state.update { it.copy(following = following) }

    /** 选了「只想弄清真假」的，只记下看过，不立事。 */
    fun pursue(playbook: Playbook) =
        save(openNow = true) { evidence ->
            state.value.proposal?.let { guess -> Usage.update(graph.notes) { it.guess(Usage.SITUATION, guess.situations.first().id == playbook.id) } }
            val chosen = if (playbook.id == pack.general.id) emptyList() else graph.reader.compare { Intake(pack, it).pursue(Matter(id = "", evidence = evidence), playbook) }
            graph.desk.open(Intake.look(evidence.first().title, evidence) + chosen) to emptyList()
        }

    fun attach() {
        val following = state.value.following ?: return
        save(openNow = false) { evidence ->
            val reply = if (following.asReply) Reply(UUID.randomUUID().toString(), following.text.trim(), following.stance, graph.desk.today) else null
            val events = graph.reader.compare { Intake(pack, it).attach(following.matter, evidence, reply, incoming.into) }
            following.guess?.takeIf { following.asReply }?.let { guess -> Usage.update(graph.notes) { it.guess(Usage.STANCE, guess.stance == following.stance) } }
            following.matter.id to graph.desk.record(following.matter.id, *events.toTypedArray())
        }
    }

    /** 原文件、记录和提醒要一起落好。 */
    private fun save(openNow: Boolean, record: suspend (List<Evidence>) -> Pair<String, List<Change>>) {
        if (state.value.saving || state.value.examined.isEmpty()) return
        state.update { it.copy(saving = true) }
        viewModelScope.launch {
            try {
                val saved =
                    toTheEnd {
                        val evidence = describe().zip(state.value.examined) { item, examined -> graph.keeper.keep(item, examined) }
                        val (matter, changes) = record(evidence)
                        graph.reminders.plan()
                        Saved(matter, checkNotNull(graph.desk.assess(matter)).matter.title, changes, openNow)
                    }
                state.update { it.copy(saved = saved) }
            } catch (failed: IOException) {
                state.update { it.copy(saving = false, problem = failed.message ?: "没有存好，请看看手机还有没有空间") }
            }
        }
    }

    private fun describe(): List<Evidence> = state.value.run { examined.map { graph.keeper.describe(it, incoming.from, heard, LocalDateTime.now(graph.clock)) } }
}
