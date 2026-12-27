package com.lexflow.pocket.privacy

import org.junit.Assert.assertEquals
import org.junit.Test

/** 手机端特有的几种情况。两端都要遵守的在 PrivacyContractTest。号码都是编造的。 */
class SensitiveScannerTest {
    private fun kinds(text: String) = SensitiveScanner.scan(text).map { it.kind }

    private fun mask(text: String) = AliasBook().mask(text)

    @Test
    fun `截图切掉了最后几位，号码一样要遮`() {
        assertEquals("换号了，新号码【手机号_001】", mask("换号了，新号码1380000781"))
        assertEquals("【手机号_001】", mask("138 0000 78"))
        assertEquals("身份证【身份证号_001】", mask("身份证99010119720617584"))
        assertEquals("打到【银行卡_001】", mask("打到6222 0200 0000 0000"))
        assertEquals("发到【邮箱_001】", mask("发到demo@example"))
    }

    @Test
    fun `认错了一位，校验过不了也要遮`() {
        assertEquals(listOf(SensitiveKind.ID_CARD), kinds("110101199003071234"))
        assertEquals(listOf(SensitiveKind.BANK_CARD), kinds("6222020000000000019"))
        assertEquals("空隙被认成了一个点", "卡号【银行卡_001】，晚上都在", mask("卡号62220200.0000000018，晚上都在"))
        assertEquals("【手机号_001】", mask("138.0000.0000"))
    }

    @Test
    fun `已经知道的称呼、住址和联系方式，稿子里排掉了空格也要遮`() {
        val known = mapOf("林小雨" to SensitiveKind.PERSON, "小雨" to SensitiveKind.PERSON, "示例镇东头第三家 找老林" to SensitiveKind.ADDRESS, "138 0000 0000" to SensitiveKind.MOBILE)
        val aliases = AliasBook()
        val text = "我是林小雨（小雨），住示例镇东头第三家找老林，电话13800000000。"
        val masked = aliases.mask(text, known)
        assertEquals("我是【自然人_001】（【自然人_002】），住【地址_001】，电话【手机号_001】。", masked)
        assertEquals(text, aliases.restore(masked))
    }

    @Test
    fun `普通的长数字不误遮`() {
        for (text in listOf("订单号20261201123456789", "单号7700123456", "2026年12月1日", "一共13800元", "1380.00元", "预算62000000.00元", "12月15日到1月3日", "@全体成员 明天开会", "6期还完，每期1350元")) {
            assertEquals(text, emptyList<SensitiveKind>(), kinds(text))
        }
    }
}
