package com.lexflow.youju.privacy

import com.lexflow.youju.image.RgbImage
import com.lexflow.youju.model.Box
import com.lexflow.youju.ocr.TextLine

/** 截图打码：分享或移交前，把图里的号码、地址和称呼涂掉。 */
object ScreenshotMask {
    /** 要涂掉的区域。识别时记下了每个字的位置，所以只涂号码本身，不涂整行。 */
    fun areas(lines: List<TextLine>, names: Collection<String> = emptyList()): List<Box> =
        lines.flatMap { line ->
            SensitiveScanner.scan(line.text, names).map { found -> line.boxOf(found.span.start, found.span.end) }
        }

    fun apply(image: RgbImage, lines: List<TextLine>, names: Collection<String> = emptyList()): RgbImage =
        image.covered(areas(lines, names))
}
