package com.lexflow.pocket.inspect

import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class JudgeTest {
    private class Says(override val verdict: Verdict?, basis: Basis) : Reading {
        override val cards = listOf(EvidenceCard(basis.name, basis, "", "", ""))
    }

    private fun decide(vararg readings: Reading, arrival: Arrival = Arrival.SHARED) = Judge.decide(readings.toList(), arrival)

    private val picture = { verdict: Verdict? -> Says(verdict, Basis.MODEL) }

    @Test
    fun `写明了的盖过模型猜的`() {
        assertEquals(Verdict.DECLARED, decide(picture(Verdict.NOTHING), Says(Verdict.DECLARED, Basis.MARK)).verdict)
        assertEquals("没看出来和写明了同时出现，两张卡都在", 2, decide(picture(Verdict.NOTHING), Says(Verdict.DECLARED, Basis.MARK)).cards.size)
    }

    @Test
    fun `没看成的不算数，说法不一就说没法判断`() {
        assertEquals("没人说话，只看画面", Verdict.NOTHING, decide(picture(Verdict.NOTHING), picture(null)).verdict)
        assertEquals(Verdict.UNCLEAR, decide(picture(Verdict.NOTHING), picture(Verdict.UNCLEAR)).verdict)
        assertEquals(Verdict.CLUES, decide(picture(Verdict.UNCLEAR), picture(Verdict.CLUES)).verdict)
        assertEquals(Verdict.UNCLEAR, decide().verdict)
    }

    @Test
    fun `能核对的卡排前面，拍摄凭证和模型打架时说清楚`() {
        val result = decide(picture(Verdict.CLUES), Says(Verdict.CAPTURED, Basis.CREDENTIAL))
        assertEquals(Verdict.CAPTURED, result.verdict)
        assertEquals(listOf("CREDENTIAL", "MODEL", "conflict"), result.cards.map { it.id })
    }

    @Test
    fun `相机签过名的照片上写着是 AI 做的，说清楚照片是真拍的、字说的是被拍的东西`() {
        val result = decide(Says(Verdict.DECLARED, Basis.MARK), Says(Verdict.CAPTURED, Basis.CREDENTIAL))
        assertEquals(Verdict.DECLARED, result.verdict)
        assertTrue("说的是被拍的内容" in result.cards.single { it.id == "conflict" }.support)
        assertTrue("只有凭证，没有冲突", decide(Says(Verdict.CAPTURED, Basis.CREDENTIAL)).cards.none { it.id == "conflict" })
    }

    @Test
    fun `截图来的，提醒没找到标识说明不了什么`() {
        assertTrue(decide(arrival = Arrival.SCREENSHOT).cards.any { it.id == "indirect" })
        assertTrue(decide().cards.isEmpty())
    }

    @Test
    fun `截图上没看出来，先请用户去要原文件；写明了的，还是能核对的在前`() {
        assertEquals(listOf("indirect", "MODEL"), decide(picture(Verdict.NOTHING), arrival = Arrival.SCREENSHOT).cards.map { it.id })
        assertEquals(listOf("MARK", "MODEL", "indirect"), decide(picture(Verdict.NOTHING), Says(Verdict.DECLARED, Basis.MARK), arrival = Arrival.SCREENSHOT).cards.map { it.id })
        assertEquals("复制来的文字没有原文件可要", listOf("MODEL", "indirect"), decide(picture(Verdict.NOTHING), arrival = Arrival.TYPED).cards.map { it.id })
    }
}
