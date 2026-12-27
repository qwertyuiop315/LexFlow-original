package com.lexflow.zuoshu.capture

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.lexflow.zuoshu.Graph
import com.lexflow.zuoshu.desk.Usage
import com.lexflow.zuoshu.desk.toTheEnd
import com.lexflow.zuoshu.knowledge.KnowledgePack
import com.lexflow.zuoshu.knowledge.Playbook
import com.lexflow.zuoshu.matter.Change
import com.lexflow.zuoshu.matter.Intake
import com.lexflow.zuoshu.matter.Matter
import com.lexflow.zuoshu.model.Day
import java.io.IOException
import java.time.Duration
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** 留底页走到哪一步了。 */
sealed interface CaptureState {
    data class Reading(val done: Int = 0, val total: Int = 0) : CaptureState

    /** 粘贴的聊天里有几个昵称，请用户指出哪个是自己。 */
    data class WhoAmI(val names: List<String>) : CaptureState

    data class Review(val form: CaptureForm, val captured: Captured?, val others: List<Matter>) : CaptureState

    data class Saved(val matter: String, val title: String, val remindOn: Day?, val changes: List<Change>, val followed: Boolean) : CaptureState

    data class Failed(val message: String) : CaptureState
}

class CaptureViewModel(private val graph: Graph) : ViewModel() {
    private val current = MutableStateFlow<CaptureState>(CaptureState.Reading())
    val state: StateFlow<CaptureState> = current.asStateFlow()
    val pack: KnowledgePack get() = graph.desk.pack
    val today: Day get() = graph.desk.today

    private var incoming = Incoming()
    private var started = false
    private val openedAt = graph.clock.instant()

    fun start(incoming: Incoming) {
        if (started) return
        started = true
        this.incoming = incoming
        read()
    }

    private fun read() {
        current.value = CaptureState.Reading()
        viewModelScope.launch {
            current.value =
                try {
                    if (incoming.isEmpty) {
                        review(CaptureForm.blank(checkNotNull(pack.playbook(KnowledgePack.GENERAL))), null)
                    } else {
                        val captured = graph.capturer.read(incoming) { done, total -> current.value = CaptureState.Reading(done, total) }
                        review(CaptureForm.from(captured), captured)
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (needed: NeedsMyName) {
                    CaptureState.WhoAmI(needed.names)
                } catch (unreadable: IOException) {
                    CaptureState.Failed(unreadable.message ?: "这张图打不开")
                } catch (denied: SecurityException) {
                    CaptureState.Failed("没有权限读这张图，请从相册重新分享一次")
                }
        }
    }

    private suspend fun review(form: CaptureForm, captured: Captured?) =
        CaptureState.Review(form, captured, graph.desk.matters().filter { it.outcome == null })

    /** 记住这个昵称，下次就不再问。 */
    fun iAm(name: String) {
        viewModelScope.launch {
            graph.settings.update { it.copy(myNames = it.myNames + name) }
            read()
        }
    }

    fun edit(form: CaptureForm) {
        val state = current.value as? CaptureState.Review ?: return
        current.value = state.copy(form = form)
    }

    /** 认错了：改成 [matter] 的后续；为空就另起一件。 */
    fun attachTo(matter: Matter?) {
        val state = current.value as? CaptureState.Review ?: return
        val captured = state.captured ?: return
        viewModelScope.launch {
            val again = graph.capturer.reassign(captured, matter)
            current.value = state.copy(form = CaptureForm.from(again), captured = again)
        }
    }

    /** 换一类事：用户没改过名字的话，名字也跟着换。 */
    fun classify(playbook: Playbook) {
        val state = current.value as? CaptureState.Review ?: return
        val title = if (state.form.title == state.form.playbook.subject) playbook.subject else state.form.title
        current.value = state.copy(form = state.form.copy(playbook = playbook, title = title, placed = emptySet()))
    }

    fun save() {
        val state = current.value as? CaptureState.Review ?: return
        if (!state.form.complete) return
        viewModelScope.launch { current.value = toTheEnd { keep(state) } }
    }

    /** 原图、记录和提醒要一起落好。 */
    private suspend fun keep(state: CaptureState.Review): CaptureState.Saved {
        val form = state.form
        val evidence = state.captured?.let { graph.capturer.keep(it, form.counterpart, form.slot) }.orEmpty()
        val confirmed = form.confirmed(state.captured, evidence, today)
        val due = confirmed.promise?.due?.takeIf { it > today }
        recordUsage(state)
        val matter = form.matter
        val saved =
            if (matter == null) {
                CaptureState.Saved(graph.desk.open(Intake.open(confirmed)), confirmed.title, due, emptyList(), followed = false)
            } else {
                val changes = graph.desk.record(matter, *Intake.follow(confirmed).toTypedArray())
                CaptureState.Saved(matter, confirmed.title, due, changes, followed = true)
            }
        graph.reminders.plan()
        return saved
    }

    private suspend fun recordUsage(state: CaptureState.Review) {
        val recognised = state.captured?.let(CaptureForm::from) ?: return
        val seconds = Duration.between(openedAt, graph.clock.instant()).seconds.toInt()
        Usage.update(graph.notes) { it.after(recognised, state.form, seconds) }
    }
}
