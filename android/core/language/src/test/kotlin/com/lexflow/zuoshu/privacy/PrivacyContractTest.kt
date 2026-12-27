package com.lexflow.zuoshu.privacy

import java.io.File
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test

/** 与 backend/tests/test_privacy_contract.py 用同一组用例。 */
class PrivacyContractTest {
    private val cases = Json.parseToJsonElement(File("../../../contracts/privacy-cases.json").readText()).jsonObject

    private fun each(group: String, check: (JsonObject) -> Unit) = cases.getValue(group).jsonArray.forEach { check(it.jsonObject) }

    private fun JsonObject.text(key: String) = getValue(key).jsonPrimitive.content

    @Test
    fun `和电脑端生成同样的占位符`() = each("mask") { assertEquals(it.text("masked"), AliasBook().mask(it.text("text"))) }

    @Test
    fun `普通内容不动`() = each("keep") { assertEquals(it.text("why"), it.text("text"), AliasBook().mask(it.text("text"))) }

    @Test
    fun `和电脑端查出同样的遗漏`() =
        each("exposed") { case ->
            assertEquals(case.text("text"), case.getValue("kinds").jsonArray.map { it.jsonPrimitive.content }, OutboundCheck.exposed(listOf(case.text("text"))))
        }
}
