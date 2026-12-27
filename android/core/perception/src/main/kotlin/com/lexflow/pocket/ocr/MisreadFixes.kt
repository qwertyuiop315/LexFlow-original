package com.lexflow.pocket.ocr

/**
 * 修正几种看得出来的误认。每条都只替换单个字符，不改变长度，
 * 这样每个字在图上的位置仍然对得上。
 */
internal object MisreadFixes {
    private val FIXES =
        listOf(
            // 「¥5465.00」的货币符号常被认成问号。
            Regex("""[?？](?=\d{1,3}(?:,\d{3})+(?!\d)|\d+\.\d{2}(?!\d))""") to "¥",
            // 「五百一十八」里的「一」又细又平，容易认成破折号。
            Regex("""(?<=[第零一二三四五六七八九十百千万（(])[—－-](?=[十百千万）)条章节]|$)""") to "一",
            Regex("""(?<=[百千])[—－](?=[\u4e00-\u9fff¥￥\d])""") to "一",
            // 「5,858元」的逗号认成小数点；金额不会有三位小数。
            Regex("""(?<=\b\d{1,3})\.(?=\d{3}(?:元|块|圆))""") to ",",
            // 夹在数字中间的字母 O 和 l。
            Regex("""(?<=\d)[oO](?=\d)""") to "0",
            Regex("""(?<=\d)[lI|](?=\d)""") to "1",
            // 邮箱和网址结尾的「.c0m」。
            Regex("""(?<=[a-z0-9]\.c)0(?=m(?![a-z0-9]))""") to "o",
        )

    fun apply(text: String): String = FIXES.fold(text) { fixed, (pattern, replacement) -> pattern.replace(fixed, replacement) }
}
