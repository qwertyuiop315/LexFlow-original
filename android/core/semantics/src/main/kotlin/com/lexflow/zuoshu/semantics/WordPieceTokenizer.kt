package com.lexflow.zuoshu.semantics

import java.io.InputStream
import java.text.Normalizer
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.decodeFromStream

/** 把文字切成模型认识的词片：汉字一字一片，英文和数字按词表里最长的片段切。 */
class WordPieceTokenizer(private val vocabulary: Map<String, Int>) {
    private val begin = vocabulary.getValue("[CLS]").toLong()
    private val end = vocabulary.getValue("[SEP]").toLong()
    private val unknown = vocabulary.getValue("[UNK]").toLong()

    /** [limit] 含首尾两个标记；超出的部分截掉。 */
    fun encode(text: String, limit: Int): LongArray {
        val pieces = WORD.findAll(plain(text)).flatMap { split(it.value) }.take(limit - 2).toList()
        return longArrayOf(begin) + pieces + end
    }

    /** 词表里只有小写、不带音标的字母。 */
    private fun plain(text: String): String = Normalizer.normalize(text.lowercase(), Normalizer.Form.NFD).replace(MARKS, "")

    private fun split(word: String): List<Long> {
        val pieces = mutableListOf<Long>()
        var start = 0
        while (start < word.length) {
            val prefix = if (start > 0) "##" else ""
            val stop = (word.length downTo start + 1).firstOrNull { prefix + word.substring(start, it) in vocabulary } ?: return listOf(unknown)
            pieces += vocabulary.getValue(prefix + word.substring(start, stop)).toLong()
            start = stop
        }
        return pieces
    }

    @Serializable
    private data class TokenizerFile(val model: Model)

    @Serializable
    private data class Model(val vocab: Map<String, Int>)

    companion object {
        private val WORD = Regex("""[\u3400-\u9fff\uf900-\ufaff]|[a-z0-9]+|[^\sa-z0-9\u3400-\u9fff\uf900-\ufaff]""")
        private val MARKS = Regex("""\p{Mn}+""")
        private val JSON = Json { ignoreUnknownKeys = true }

        /** 读取模型附带的 tokenizer.json。 */
        @OptIn(ExperimentalSerializationApi::class)
        fun read(input: InputStream): WordPieceTokenizer = WordPieceTokenizer(JSON.decodeFromStream<TokenizerFile>(input).model.vocab)
    }
}
