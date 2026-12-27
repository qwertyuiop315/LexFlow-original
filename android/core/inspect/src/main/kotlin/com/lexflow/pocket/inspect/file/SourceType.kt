package com.lexflow.pocket.inspect.file

/** 来源类型说明了什么。[MADE] 和 [PARTLY] 是写明用了 AI，[CAPTURED] 是写明拍摄或扫描得来。 */
internal enum class Origin { MADE, PARTLY, CAPTURED, OTHER }

/**
 * IPTC 的「数字来源类型」词表，国际上图片、视频通用，内容凭证里也用它。
 *
 * 取值和含义照 http://cv.iptc.org/newscodes/digitalsourcetype/ （2025.1 版），
 * 最后两个是内容凭证规范 2.5 自己加的。
 */
internal enum class SourceType(val code: String, val meaning: String, val origin: Origin) {
    TRAINED("trainedAlgorithmicMedia", "由训练出来的生成式 AI 生成", Origin.MADE),
    WITH_TRAINED("compositeWithTrainedAlgorithmicMedia", "用生成式 AI 改过或补过", Origin.PARTLY),
    WITH_SYNTHETIC("compositeSynthetic", "由多种素材拼合，其中至少一种是生成式 AI 做的", Origin.PARTLY),
    CAPTURE("digitalCapture", "用数码相机或录音设备拍摄、录制", Origin.CAPTURED),
    COMPUTATIONAL("computationalCapture", "用手机等设备拍摄，由算法合成多次曝光", Origin.CAPTURED),
    MANY_CAPTURES("compositeCapture", "由多次拍摄的画面拼合", Origin.CAPTURED),
    NEGATIVE("negativeFilm", "从底片扫描", Origin.CAPTURED),
    POSITIVE("positiveFilm", "从正片扫描", Origin.CAPTURED),
    PRINT("print", "从纸质照片扫描", Origin.CAPTURED),
    COMPOSITE("composite", "由多种素材拼合，可能有也可能没有 AI 做的", Origin.OTHER),
    VIRTUAL("virtualRecording", "录下的虚拟活动，可能有也可能没有 AI 做的", Origin.OTHER),
    ALGORITHM("algorithmicMedia", "由算法生成，不是训练出来的 AI", Origin.OTHER),
    ENHANCED("algorithmicallyEnhanced", "用算法修过，没有生成新内容", Origin.OTHER),
    HUMAN_EDITS("humanEdits", "由人用软件修改过", Origin.OTHER),
    CREATION("digitalCreation", "由人用软件创作", Origin.OTHER),
    DATA_DRIVEN("dataDrivenMedia", "由数据生成的图表等", Origin.OTHER),
    SCREEN("screenCapture", "屏幕截图或录屏", Origin.OTHER),
    ART("digitalArt", "由人用软件创作（旧写法）", Origin.OTHER),
    MINOR_EDITS("minorHumanEdits", "由人做过少量修改（旧写法）", Origin.OTHER),
    SOFTWARE("softwareImage", "由软件生成（旧写法）", Origin.OTHER),
    TRAINED_DATA("trainedAlgorithmicData", "由训练出来的 AI 生成的数据", Origin.MADE),
    EMPTY("empty", "空白画布", Origin.OTHER),
    ;

    val ai: Boolean get() = origin == Origin.MADE || origin == Origin.PARTLY

    companion object {
        /** 有的写完整网址，有的写 https，有的只写最后一截，所以只比最后一截。 */
        fun of(value: String): SourceType? = value.trim().trimEnd('/').substringAfterLast('/').let { last -> entries.firstOrNull { it.code.equals(last, ignoreCase = true) } }
    }
}
