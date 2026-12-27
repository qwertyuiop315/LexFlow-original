package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.EvidenceKind
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Inspection
import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.PloySign
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import com.lexflow.pocket.semantics.MeaningLikeness
import com.lexflow.pocket.semantics.OnnxSentenceEncoder
import com.lexflow.pocket.semantics.WordPieceTokenizer
import java.time.Instant
import java.time.LocalDate

/** 引擎的规则用一个小剧本来测，正式剧本改了内容不会牵连这里。 */
internal val PACK: KnowledgePack = pack("/sample")
internal val LIKENESS_BOOK = PACK.playbook("likeness")!!

internal fun pack(folder: String): KnowledgePack = KnowledgePack.load { checkNotNull(Story::class.java.getResource("$folder/$it")) { "缺少 $it" }.readText() }

private fun model(name: String) = checkNotNull(Story::class.java.getResourceAsStream("/$name")) { "缺少模型文件 $name" }

/** 随应用发布的句向量模型。 */
internal val LIKENESS =
    MeaningLikeness(
        OnnxSentenceEncoder(model("bge-small-zh-v1.5-q.onnx").readBytes(), WordPieceTokenizer.read(model("bge-small-zh-v1.5-q-tokenizer.json")), threads = 2),
    )

/** 发现内容的那天：2026 年 12 月 1 日，星期二。 */
internal val START: LocalDate = LocalDate.of(2026, 12, 1)

internal val SHA = "a".repeat(64)

internal fun card(basis: Basis, id: String = basis.name.lowercase()) = EvidenceCard(id, basis, "${basis.label}：看到的内容", "能支持的", "不能判断的")

internal fun inspection(verdict: Verdict, vararg bases: Basis, media: Media = Media.VIDEO, signs: List<PloySign> = emptyList()) =
    Inspection(media, Arrival.SHARED, verdict, bases.map { card(it) }, signs, listOf("规则 1"), Instant.ofEpochSecond(1_800_000_000), 1200)

internal fun video(verdict: Verdict = Verdict.CLUES, vararg bases: Basis = arrayOf(Basis.MODEL), id: String = "v1", text: String? = null) =
    Evidence(id, "带货视频", EvidenceKind.VIDEO, "短视频", sha256 = SHA, text = text, inspection = inspection(verdict, *bases))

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

    fun assess(today: LocalDate = START) = Assessment(matter.playbook?.let(PACK::playbook) ?: PACK.general, matter, today)
}

/** 有人把我的脸换进带货视频：看过、选了处境、答了第一个问题。 */
internal fun faceStory(evidence: Evidence = video()) =
    Story(
        MatterEvent.Opened("带货视频", counterpart = "某某好物"),
        MatterEvent.EvidenceAdded(evidence),
        MatterEvent.SituationChosen("likeness", "肖像被盗用"),
        MatterEvent.QuestionAnswered("allowed", "no"),
    )

internal fun Story.place(element: String, slot: String) = apply {
    add(MatterEvent.EvidenceAdded(Evidence("e-$slot", slot, EvidenceKind.SCREENSHOT, "相册")))
    add(MatterEvent.EvidencePlaced("e-$slot", element, slot))
}

internal fun Story.withPage() = place("used", "page")

internal fun reply(act: Stance, text: String, on: LocalDate, id: String = "r-$on") = MatterEvent.ReplyReceived(Reply(id, text, act, on))

/** 照剧本办一步，等几天、算不算找过对方都由剧本定。 */
internal fun Story.takes(option: String, on: LocalDate) = add(PACK.playbook(matter.playbook!!)!!.option(option)!!.taken(on, "测试"))
