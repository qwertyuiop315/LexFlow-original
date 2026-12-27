package com.lexflow.pocket.knowledge

import com.lexflow.pocket.model.Media
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.Stance
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** 用随应用发布的那一份知识包来测，剧本写错了这里就过不去。 */
class KnowledgePackTest {
    private val read = { path: String -> checkNotNull(javaClass.classLoader?.getResource(path)) { "没有 $path" }.readText() }
    private val pack = KnowledgePack.load(read)

    @Test
    fun `随应用发布的知识包能完整读出来`() {
        assertEquals(8, pack.playbooks.size)
        assertEquals("general", pack.general.id)
        assertTrue(pack.lawList.all { pack.articlesOf(it).isNotEmpty() })
        assertEquals("《中华人民共和国民法典》第一千零一十九条", pack.cite("civil-1019"))
    }

    @Test
    fun `每个剧本对每种鉴别结论都有说法，也有相近的案例`() {
        for (book in pack.playbooks) {
            for (verdict in Verdict.entries) assertNotNull("${book.id} ${verdict.label}", book.role(verdict))
            assertTrue(book.id, pack.casesOf(book).isNotEmpty())
        }
    }

    @Test
    fun `除了只想弄清真假，对方的每种态度都有应对`() {
        for (book in pack.playbooks - pack.general) assertEquals(book.id, Stance.entries.toSet(), book.replies.map { it.act }.toSet())
    }

    @Test
    fun `引用断了，整包都不采用`() {
        val broken = { path: String -> if (path == "playbooks/likeness.json") read(path).replace("\"civil-1018\"", "\"civil-9999\"") else read(path) }
        val error = assertThrows(IllegalArgumentException::class.java) { KnowledgePack.load(broken) }
        assertTrue(error.message.orEmpty(), "civil-9999" in error.message.orEmpty())
    }

    @Test
    fun `少写一种结论，整包都不采用`() {
        val broken = { path: String -> if (path == "playbooks/impostor.json") read(path).replace("\"unclear\"\n", "\"clues\"\n") else read(path) }
        assertThrows(IllegalArgumentException::class.java) { KnowledgePack.load(broken) }
    }

    @Test
    fun `要转钱又催得急的，先猜是有人冒充`() {
        val books = pack.rank("妈我换号码了，急用钱，先转账给我", Media.TEXT, setOf(Ploy.MONEY, Ploy.HURRY, Ploy.NEW_CONTACT))
        assertEquals("impostor", books.first().id)
    }

    @Test
    fun `顾客发来坏果照片要退款的，先猜是商家的事`() {
        assertEquals("merchant", pack.rank("买家发来坏果照片，要求仅退款", Media.IMAGE, emptySet()).first().id)
    }

    @Test
    fun `哪类都不像时，先当成只想弄清真假`() {
        assertEquals(pack.general, pack.rank("今天天气不错", Media.TEXT, emptySet()).first())
    }

    @Test
    fun `有人冒充时，不管鉴别出什么，第一步都是止损`() {
        val firsts = mapOf("no" to "stop", "yes" to "police", "info" to "lock")
        for ((paid, first) in firsts) for (verdict in Verdict.entries) assertEquals(first, best("impostor", Now(verdict, mapOf("paid" to paid))))
    }

    @Test
    fun `脸被盗用时先存证，不雅内容接着报警，卖货的接着找平台`() {
        val sexual = mapOf("kind" to "sexual")
        assertEquals("keep", best("likeness", Now(Verdict.NOTHING, sexual)))
        assertEquals("police", best("likeness", Now(Verdict.NOTHING, sexual, tried = setOf("keep"))))
        assertEquals("platform", best("likeness", Now(Verdict.DECLARED, mapOf("kind" to "ad"), tried = setOf("keep"))))
    }

    @Test
    fun `同样只有线索，处境不同，先做的事也不同`() {
        val firsts = listOf(
            Triple("goods", mapOf("bought" to "no"), "pause"),
            Triple("merchant", mapOf("status" to "refunded"), "appeal"),
            Triple("rumor", mapOf("about" to "other"), "check"),
            Triple("publish", mapOf("person" to "other"), "consent"),
        )
        for ((book, answers, first) in firsts) assertEquals(first, best(book, Now(Verdict.CLUES, answers)))
    }

    /** 和事项引擎一样，把成立的规则加起来，取最高的。 */
    private fun best(book: String, now: Now): String =
        checkNotNull(pack.playbook(book)).options.maxBy { option -> option.fit.filter { it.`when`.holds(now) }.sumOf { it.score } }.id

    private class Now(override val verdict: Verdict, override val answers: Map<String, String>, override val tried: Set<String> = emptySet()) : Circumstances {
        override val media = emptySet<Media>()
        override val ploys = emptySet<Ploy>()
        override val lastReply: Stance? = null
        override val unanswered: Stance? = null
        override val replyCounts = emptyMap<Stance, Int>()
        override val silentDays: Int? = null
        override val evidenceReady = 0.0
        override val missingElements = emptySet<String>()
        override val knownFacts = emptySet<String>()
        override val amount: Money? = null

        override fun daysToLimit(limit: String): Int? = null
    }
}
