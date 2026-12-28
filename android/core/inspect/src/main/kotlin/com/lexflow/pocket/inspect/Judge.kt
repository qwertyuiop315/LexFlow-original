package com.lexflow.pocket.inspect

import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict

/** 合起来的结论和要展示的证据卡。 */
data class Judgement(val verdict: Verdict, val cards: List<EvidenceCard>)

/**
 * 把几种依据合成一个结论。
 *
 * 不把分数加权相加：写明了的盖过猜的，能核对的盖过模型估计。两边说法不一时，把冲突写成一张卡，不藏起来。
 */
object Judge {
    fun decide(readings: List<Reading>, arrival: Arrival): Judgement {
        val verdict = combine(readings.mapNotNull { it.verdict })
        val indirect = indirect(arrival)
        val cards = (readings.flatMap { it.cards } + listOfNotNull(conflict(readings), indirect)).sortedBy { it.basis }
        return Judgement(verdict, if (indirect != null && askForOriginal(verdict, arrival)) listOf(indirect) + (cards - indirect) else cards)
    }

    /** 截图上什么都没看出来时，最有用的不是模型分数，是「去要原来的文件」，所以放在最前面。 */
    private fun askForOriginal(verdict: Verdict, arrival: Arrival) = arrival != Arrival.TYPED && (verdict == Verdict.NOTHING || verdict == Verdict.UNCLEAR)

    private fun combine(verdicts: List<Verdict>): Verdict =
        when {
            Verdict.DECLARED in verdicts -> Verdict.DECLARED
            Verdict.CAPTURED in verdicts -> Verdict.CAPTURED
            Verdict.CLUES in verdicts -> Verdict.CLUES
            Verdict.UNCLEAR in verdicts || verdicts.isEmpty() -> Verdict.UNCLEAR
            else -> Verdict.NOTHING
        }

    /** 相机签过名，画面上却写着是 AI 做的，或者模型说像 AI。两边都摆出来，不替用户抹平。 */
    private fun conflict(readings: List<Reading>): EvidenceCard? {
        val verdicts = readings.mapNotNull { it.verdict }
        if (Verdict.CAPTURED !in verdicts) return null
        if (Verdict.DECLARED in verdicts) return photographed()
        if (Verdict.CLUES !in verdicts) return null
        return EvidenceCard(
            id = "conflict",
            basis = Basis.QUALITY,
            observation = "拍摄凭证是有效的，别的依据却指向 AI。",
            support = "拍摄凭证能核对，所以结论以它为准。",
            limit = "拍摄凭证只说明这个文件是相机拍的。对着屏幕或照片翻拍，也能拍出有效的凭证，要看清画面里拍的是什么。",
        )
    }

    /** 改过画面，相机的签名就对不上了。签名有效，说明字是拍的时候就在那里的。 */
    private fun photographed() =
        EvidenceCard(
            id = "conflict",
            basis = Basis.QUALITY,
            observation = "文件带着有效的拍摄凭证，画面上又写着是 AI 做的。",
            support = "多半是拿相机拍下了一份 AI 做的东西：照片是真拍的，「AI 生成」说的是被拍的内容。",
            limit = "那行字也可能是别人写上去、贴上去的，要看清它写在哪里、说的是什么。能找到被拍的原文件，再查一次更稳妥。",
        )

    /** 不是原文件时，没找到标识说明不了什么。 */
    private fun indirect(arrival: Arrival): EvidenceCard? {
        if (arrival.original) return null
        return EvidenceCard(
            id = "indirect",
            basis = Basis.QUALITY,
            observation = "这份内容是${arrival.label}，不是原来的文件。",
            support = "能看画面和文字，也能保存你当时看到的样子。",
            limit = "原文件里的标识和凭证不会跟过来，没找到不等于没有。能拿到原文件的话，把原文件分享过来再看一次。",
        )
    }
}
