package com.lexflow.pocket.inspect

import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict

/**
 * 从某个角度看一遍的结果：文件里的标识、画面上的字，或者某个模型的读数。
 *
 * [verdict] 是它单独支持的结论。为空表示它没看成，或者没什么可说的，不影响别的依据。
 */
interface Reading {
    val verdict: Verdict?
    val cards: List<EvidenceCard>
}
