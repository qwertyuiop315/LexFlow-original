package com.lexflow.pocket.semantics

import com.lexflow.pocket.language.Likeness
import com.lexflow.pocket.language.StanceCues
import com.lexflow.pocket.model.Stance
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
        val classifier = ExampleStances(likeness)
        val expected = mapOf("你说的那个人根本不是你" to Stance.DENY, "这个我们管不了，您自己想办法" to Stance.REFUSE)
        expected.forEach { (text, stance) ->
            assertTrue("$text 光靠线索把握不足", StanceCues.judge(text).confidence < 0.4f)
            val judged = classifier.judge(text)
            assertEquals("$text → ${judged.reasons}", stance, judged.stance)
            assertTrue(judged.reasons.single().startsWith("意思接近"))
        }
    }

    @Test
    fun `线索清楚时不受例句影响`() {
        val misled = Likeness { _, example -> if (example == "已经删掉了，不好意思") 1f else 0f }
        assertEquals(Stance.REFUSE, ExampleStances(misled).judge("您的投诉不予受理").stance)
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
