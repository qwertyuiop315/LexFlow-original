package com.lexflow.zuoshu.platform.net

import com.lexflow.zuoshu.handoff.ServerAddress
import com.lexflow.zuoshu.matter.Approval
import com.lexflow.zuoshu.platform.actions.ActionRunner
import com.lexflow.zuoshu.privacy.AliasBook
import kotlinx.serialization.Serializable

@Serializable
private data class PolishRequest(val text: String, val tone: String)

@Serializable
private data class PolishAnswer(val text: String, val notes: List<String> = emptyList())

/** 云端给的改写稿，已经换回真名。[notes] 说明改了什么。 */
data class Polished(val text: String, val notes: List<String>)

/**
 * 请云端大模型润色文稿。默认关闭，每次都要确认。
 *
 * 发出去的只有占位符文本；回来的稿子占位符少了一个或多了一个都不采用，
 * 采用后仍要过一遍和本地稿件同样的核对。
 */
class CloudAssist(private val http: MeteredHttp, private val runner: ActionRunner) {
    suspend fun polish(approval: Approval, server: ServerAddress, tone: String, aliases: AliasBook): Polished? =
        runner.perform(approval) { action ->
            val answer = http.put(server, "/pocket/assist/polish", "云端润色", PolishRequest.serializer() to PolishRequest(action.content, tone), PolishAnswer.serializer(), method = "POST")
            if (placeholders(answer.text) != placeholders(action.content)) throw ServerException("改写稿弄丢了部分信息，没有采用")
            Polished(aliases.restore(answer.text), answer.notes)
        }

    private fun placeholders(text: String): Set<String> = AliasBook.PLACEHOLDER.findAll(text).map { it.value }.toSet()
}
