package com.lexflow.zuoshu.matter

/** 从材料里认出来的地点，[from] 是哪份材料。 */
data class FoundPlace(val place: String, val from: String)

/**
 * 从存下的材料里找事情发生的地方，如合同上的「房屋坐落」。
 *
 * 只认标明了是房屋、工作或店铺地址的，合同双方自己的住址不算。认出来的只是建议，由用户核对。
 */
object PlaceFinder {
    private val LABELLED = Regex("""(?:房屋(?:坐落|地址|位置)|坐落|(?:工作|上班|用工)地[点址]|(?:店铺|门店|经营)地址|经营场所)(?:位于|于|在|为|是)?[ :：]*([^，。；;、\n]{6,50})""")
    private val PLACE = Regex("""[市区县镇乡村路街巷道][^，。；;]*[号栋幢楼室层座店]""")

    fun find(matter: Matter): FoundPlace? =
        matter.evidence.asReversed().firstNotNullOfOrNull { evidence ->
            LABELLED.findAll(evidence.text.orEmpty()).map { it.groupValues[1].trim() }.firstOrNull(PLACE::containsMatchIn)?.let { FoundPlace(it, evidence.title) }
        }
}
