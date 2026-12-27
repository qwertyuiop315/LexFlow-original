package com.lexflow.pocket.semantics

import com.lexflow.pocket.language.CueClassifier
import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.Utterance
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.model.SpeechAct
import kotlin.math.abs
import org.junit.AfterClass
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** 用随应用发布的那份模型来测，不用假模型。 */
class SemanticsTest {
    @Test
    fun `汉字一字一片，词表里没有的词整个算不认识`() {
        val tokenizer = WordPieceTokenizer(listOf("[CLS]", "[SEP]", "[UNK]", "押", "金", "ok", "20", "##26").withIndex().associate { it.value to it.index })
        assertArrayEquals(longArrayOf(0, 3, 4, 5, 1), tokenizer.encode("押金 OK", 16))
        assertArrayEquals(longArrayOf(0, 6, 7, 2, 1), tokenizer.encode("2026 xyz", 16))
        assertArrayEquals("太长时截断，但保留结尾标记", longArrayOf(0, 3, 1), tokenizer.encode("押金押金", 3))
    }

    @Test
    fun `意思相近的话更接近，同一句话是 1`() {
        assertEquals(1f, likeness.between("押金退给你", "押金退给你"), 1e-3f)
        val near = likeness.between("房东不肯退押金", "租房保证金要不回来")
        val far = likeness.between("房东不肯退押金", "周末去爬山")
        assertTrue("$near 应当明显大于 $far", near > far + 0.1f)
        assertTrue("交换顺序结果不变", abs(near - likeness.between("租房保证金要不回来", "房东不肯退押金")) < 1e-5f)
    }

    @Test
    fun `线索认不出的说法，靠例句补上，并说出像哪一句`() {
        val classifier = ExampleClassifier(likeness)
        fun judge(text: String) = classifier.judge(Utterance(text, Speaker.OTHER))
        val expected = mapOf("我可没借过你钱" to SpeechAct.DENY, "哪有这回事" to SpeechAct.DENY, "还在走审批" to SpeechAct.DELAY, "钥匙我留桌上了" to SpeechAct.INFORM)
        expected.forEach { (text, act) ->
            assertTrue("$text 光靠线索把握不足", CueClassifier.judge(Utterance(text, Speaker.OTHER)).confidence < 0.4f)
            assertEquals(text, act, judge(text).act)
            assertTrue(judge(text).reasons.single().startsWith("意思接近"))
        }
    }

    @Test
    fun `线索清楚时不受例句影响`() {
        val misled = Likeness { _, example -> if (example == "在吗") 1f else 0f }
        assertEquals(SpeechAct.PROMISE, ExampleClassifier(misled).judge(Utterance("周五前一定转给你", Speaker.OTHER)).act)
    }

    private companion object {
        val encoder =
            OnnxSentenceEncoder(resource("bge-small-zh-v1.5-q.onnx").readBytes(), WordPieceTokenizer.read(resource("bge-small-zh-v1.5-q-tokenizer.json")), threads = 2)
        val likeness = MeaningLikeness(encoder)

        fun resource(name: String) = checkNotNull(SemanticsTest::class.java.classLoader.getResourceAsStream(name)) { "缺少模型文件 $name" }

        @JvmStatic
        @AfterClass
        fun close() = encoder.close()
    }
}
