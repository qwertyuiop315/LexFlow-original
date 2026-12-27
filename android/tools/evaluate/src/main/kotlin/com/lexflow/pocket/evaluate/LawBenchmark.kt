package com.lexflow.pocket.evaluate

import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.language.TextSimilarity
import com.lexflow.pocket.matter.LawSearch
import com.lexflow.pocket.matter.LawSearch.Shares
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
    private val asked = pack.lawList.flatMap(pack::articlesOf).flatMap { it.asked }.map(TextSimilarity::pairs)
    private val likeness = sentenceLikeness(threads = 4)

    fun run(file: File): List<String> {
        val (known, fresh) = JSON.decodeFromString<LawQuestions>(file.readText()).questions.partition(::alreadyKnown)
        val skipped = "去掉 ${known.size} 道和条文的常见问法太像的题，剩 ${fresh.size} 道"
        return listOf(skipped) + fresh.groupBy { it.split }.toSortedMap().flatMap { (split, part) ->
            val (related, unrelated) = part.partition { it.relevant.isNotEmpty() }
            SHARES.map { (label, shares) -> score(label, split, related.map { rank(shares, it) }).toString() } + refusals(split, related, unrelated)
        }
    }

    /** 条文带着常见问法，题目要是和其中一句差不多，答对了也说明不了什么。 */
    private fun alreadyKnown(question: LawQuestion): Boolean {
        val words = TextSimilarity.pairs(question.question)
        return asked.any { phrase -> words.intersect(phrase).size >= TOO_CLOSE * words.union(phrase).size }
    }

    /** 正确条文的名次，从 1 开始；没找到为空。 */
    private fun rank(shares: Shares, question: LawQuestion): Int? {
        val hits = LawSearch(pack, likeness, shares, minimum = 0f).search(question.question, limit = DEPTH).map { it.article.id }
        val rank = hits.indexOfFirst { it in question.relevant }.takeIf { it >= 0 }?.plus(1)
        if (verbose && shares == Shares() && rank != 1) println("  ${question.question} 应为 ${question.relevant}，第 $rank 位，前三条是 ${hits.take(3)}")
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
        const val TOO_CLOSE = 0.3
        val SHARES =
            listOf(
                "只看用词" to Shares(0f, 0f),
                "不看常见问法" to Shares(0.9f, 0f),
                "只看常见问法" to Shares(0f, 1f),
                "正式的做法" to Shares(),
            )
    }
}
