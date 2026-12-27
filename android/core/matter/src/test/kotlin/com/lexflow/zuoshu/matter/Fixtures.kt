package com.lexflow.zuoshu.matter

import com.lexflow.zuoshu.knowledge.EvidenceKind
import com.lexflow.zuoshu.knowledge.KnowledgePack
import com.lexflow.zuoshu.model.Money
import com.lexflow.zuoshu.model.Speaker
import com.lexflow.zuoshu.model.SpeechAct
import com.lexflow.zuoshu.semantics.MeaningLikeness
import com.lexflow.zuoshu.semantics.OnnxSentenceEncoder
import com.lexflow.zuoshu.semantics.WordPieceTokenizer
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime

/** 测试直接用随应用发布的那份知识包，剧本改坏了这里也会发现。 */
internal val PACK: KnowledgePack = KnowledgePack.load { File("../../../backend/app/data/everyday", it).readText() }
internal val RENT = PACK.playbook("rent-deposit")!!

private fun model(name: String) = checkNotNull(Story::class.java.classLoader.getResourceAsStream(name)) { "缺少模型文件 $name" }

/** 随应用发布的句向量模型。 */
internal val LIKENESS =
    MeaningLikeness(
        OnnxSentenceEncoder(model("bge-small-zh-v1.5-q.onnx").readBytes(), WordPieceTokenizer.read(model("bge-small-zh-v1.5-q-tokenizer.json")), threads = 2),
    )

/** 2026 年 12 月 1 日，星期二。 */
internal val START: LocalDate = LocalDate.of(2026, 12, 1)
internal val DUE: LocalDate = LocalDate.of(2026, 12, 4)

internal fun promise(id: String = "p1", due: LocalDate? = DUE, amount: Long? = 2800, partial: Boolean = false) =
    Promise(
        id = id, by = Speaker.OTHER, what = "退押金", amount = amount?.let(Money::yuan), due = due, duePhrase = "周五前",
        quote = "周五前把2800押金退你", saidAt = LocalDateTime.of(2026, 12, 1, 14, 32), partial = partial,
    )

/** 按顺序写入事件，得到最后的状态和全部记录。 */
internal class Story(vararg events: MatterEvent) {
    val records = mutableListOf<LogRecord>()

    init {
        events.forEach(::add)
    }

    val matter: Matter get() = Matter.replay("m1", records)

    fun add(event: MatterEvent) = apply {
        records += LogChain.append("m1", records.lastOrNull(), event, Instant.ofEpochSecond(1_800_000_000L + records.size))
    }

    fun assess(today: LocalDate, playbook: String = matter.playbook) = Assessment(PACK.playbook(playbook)!!, matter, today)
}

internal fun rentStory() =
    Story(MatterEvent.Opened("押金", "房东李姐", "rent-deposit"), MatterEvent.PromiseRecorded(promise()))

/** 每个要证明的事实都放进一份材料。 */
internal fun Story.withEvidence() = apply {
    RENT.elements.forEach { element ->
        add(MatterEvent.EvidenceAdded(Evidence("e-${element.id}", element.title, EvidenceKind.SCREENSHOT, "相册")))
        add(MatterEvent.EvidencePlaced("e-${element.id}", element.id, element.evidence.first().id))
    }
}

internal fun reply(act: SpeechAct, text: String, on: LocalDate, id: String = "r-$on") = MatterEvent.ReplyReceived(Reply(id, text, act, on))

internal fun acted(option: String, on: LocalDate, wait: Int = 3) = MatterEvent.ActionTaken(option, on, "微信", waitUntil = on.plusDays(wait.toLong()))

/** 照剧本办一步，等几天、算不算找过对方都由剧本定。 */
internal fun Story.takes(option: String, on: LocalDate) = add(PACK.playbook(matter.playbook)!!.option(option)!!.taken(on, "测试"))
