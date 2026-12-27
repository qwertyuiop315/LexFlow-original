package com.lexflow.pocket.evaluate

import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.LawSearch
import com.lexflow.pocket.semantics.MeaningLikeness
import com.lexflow.pocket.semantics.OnnxSentenceEncoder
import com.lexflow.pocket.semantics.WordPieceTokenizer
import java.io.File
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
private data class LawQuestions(val questions: List<LawQuestion>)

@Serializable
data class LawQuestion(val id: Int, val split: String, val question: String, val relevant: List<String>)

/** 正确条文出现在前 1、3、5 条里各占多少，以及名次倒数的平均值。 */
data class RetrievalScore(val label: String, val split: String, val questions: Int, val first: Double, val third: Double, val fifth: Double, val reciprocal: Double) {
    override fun toString(): String =
        "%-4s %s：%d 题  前 1 条 %.1f%%  前 3 条 %.1f%%  前 5 条 %.1f%%  名次倒数平均 %.3f"
            .format(split, label, questions, first * 100, third * 100, fifth * 100, reciprocal)
}

/** 随应用发布的句向量模型，从依赖包里读出。 */
fun sentenceLikeness(threads: Int): MeaningLikeness {
    fun resource(name: String) = checkNotNull(LawBenchmark::class.java.classLoader.getResourceAsStream(name)) { "缺少模型文件 $name" }
    val tokenizer = resource("bge-small-zh-v1.5-q-tokenizer.json").use(WordPieceTokenizer::read)
    return MeaningLikeness(OnnxSentenceEncoder(resource("bge-small-zh-v1.5-q.onnx").use { it.readBytes() }, tokenizer, threads))
}

/** 检验「用大白话找法条」：正确的条文排在第几位，无关的问题会不会乱给。 */
class LawBenchmark(knowledge: File, private val verbose: Boolean) {
    private val pack = KnowledgePack.load { knowledge.resolve(it).readText() }
    private val likeness = sentenceLikeness(threads = 4)

    fun run(file: File): List<String> {
        val questions = JSON.decodeFromString<LawQuestions>(file.readText()).questions
        return questions.groupBy { it.split }.toSortedMap().flatMap { (split, part) ->
            val (related, unrelated) = part.partition { it.relevant.isNotEmpty() }
            SHARES.map { (label, share) -> score(label, split, related.map { rank(share, it) }).toString() } + refusals(split, related, unrelated)
        }
    }

    /** 正确条文的名次，从 1 开始；没找到为空。 */
    private fun rank(share: Float, question: LawQuestion): Int? {
        val hits = LawSearch(pack, likeness, share, minimum = 0f).search(question.question, limit = DEPTH).map { it.article.id }
        val rank = hits.indexOfFirst { it in question.relevant }.takeIf { it >= 0 }?.plus(1)
        if (verbose && share == LawSearch.MEANING_SHARE && rank != 1) println("  ${question.question} 应为 ${question.relevant}，第 $rank 位，前三条是 ${hits.take(3)}")
        return rank
    }

    private fun score(label: String, split: String, ranks: List<Int?>): RetrievalScore {
        fun within(limit: Int) = ranks.count { it != null && it <= limit }.toDouble() / ranks.size
        return RetrievalScore(label, split, ranks.size, within(1), within(3), within(5), ranks.sumOf { it?.let { rank -> 1.0 / rank } ?: 0.0 } / ranks.size)
    }

    /** 用正式的门槛再查一遍：无关的问题应当什么都不给，相关的问题不应被误挡。 */
    private fun refusals(split: String, related: List<LawQuestion>, unrelated: List<LawQuestion>): String {
        val search = LawSearch(pack, likeness)
        fun best(question: LawQuestion) = search.search(question.question, limit = 1).firstOrNull()?.score ?: 0f
        if (verbose) println("  $split 相关问题最高分的最小值 ${related.minOf(::topScore)}，无关问题最高分 ${unrelated.map(::topScore)}")
        return "%-4s 门槛 %.2f：无关问题 %d 题，正确地没给结果 %d 题；相关问题被误挡 %d 题"
            .format(split, LawSearch.MINIMUM, unrelated.size, unrelated.count { best(it) == 0f }, related.count { best(it) == 0f })
    }

    private fun topScore(question: LawQuestion): Float = LawSearch(pack, likeness, minimum = 0f).search(question.question, limit = 1).first().score

    private companion object {
        val JSON = Json { ignoreUnknownKeys = true }
        const val DEPTH = 20
        val SHARES = listOf("只看字面" to 0f, "意思 50%" to 0.5f, "意思 70%" to 0.7f, "意思 85%" to 0.85f, "只看意思" to 1f)
    }
}
