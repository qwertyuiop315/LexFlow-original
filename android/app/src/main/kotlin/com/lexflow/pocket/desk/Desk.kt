package com.lexflow.pocket.desk

import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.matter.Assessment
import com.lexflow.pocket.matter.Change
import com.lexflow.pocket.matter.Impact
import com.lexflow.pocket.matter.LogRecord
import com.lexflow.pocket.matter.Matter
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.platform.net.KnowledgeStore
import com.lexflow.pocket.platform.storage.MatterStore
import java.time.Clock
import java.time.LocalDate
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.map

/** 办事台：把存档、法规库和今天的日期合在一起，给出每件事的判断。界面和系统入口都从这里取数。 */
class Desk(private val store: MatterStore, private val knowledge: KnowledgeStore, private val clock: Clock) {
    private val day = MutableStateFlow(LocalDate.now(clock))
    val today: LocalDate get() = LocalDate.now(clock)
    val pack: KnowledgePack get() = knowledge.pack.value

    /** 全部事项的判断，有新记录、换了法规库、过了一天都会重算。 */
    val board: Flow<List<Assessment>> =
        combine(store.matters, knowledge.pack, day) { matters, pack, today -> matters.map { Assessment(pack.playbookOf(it), it, today) } }

    fun watch(matter: String): Flow<Assessment?> = board.map { all -> all.find { it.matter.id == matter } }

    /** 回到前台或后台任务运行时调用，过了零点就按新的一天算。 */
    fun refreshDay() {
        day.value = today
    }

    suspend fun matters(): List<Matter> = store.all()

    suspend fun assess(matter: String): Assessment? = store.get(matter)?.let(::assess)

    suspend fun history(matter: String): List<LogRecord> = store.history(matter)

    suspend fun open(events: List<MatterEvent>): String = store.create(*events.toTypedArray())

    /** 记下新情况，返回因此跟着变了什么。 */
    suspend fun record(matter: String, vararg events: MatterEvent): List<Change> {
        val before = checkNotNull(assess(matter)) { "找不到这件事" }
        store.append(matter, *events)
        return Impact.between(before, checkNotNull(assess(matter)))
    }

    private fun assess(matter: Matter) = Assessment(pack.playbookOf(matter), matter, today)

    /** 还没说清处境的，先按「只想弄清真假」讲。 */
    private fun KnowledgePack.playbookOf(matter: Matter): Playbook = matter.playbook?.let(::playbook) ?: general
}
