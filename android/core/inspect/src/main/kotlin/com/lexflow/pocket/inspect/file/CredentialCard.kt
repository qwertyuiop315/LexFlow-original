package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.file.c2pa.Check
import com.lexflow.pocket.inspect.file.c2pa.Credential
import com.lexflow.pocket.inspect.file.c2pa.State
import com.lexflow.pocket.inspect.file.c2pa.Statement
import com.lexflow.pocket.model.Basis
import com.lexflow.pocket.model.EvidenceCard
import java.time.Instant
import java.time.ZoneId

/** 把核对过的内容凭证写成证据卡。对不上的凭证另用一种写法，不能看起来像有效的。 */
internal class CredentialCard(private val credential: Credential) {
    private val active = credential.active
    private val signer = active.signer
    private val name = signer?.name ?: "不明单位"

    fun card(): EvidenceCard = if (credential.broken) broken() else sound()

    private fun sound(): EvidenceCard {
        val sources = credential.sources
        val ai = sources.filter { it.ai }
        return EvidenceCard(
            id = "credential",
            basis = Basis.CREDENTIAL,
            observation =
                when {
                    credential.captured -> "文件带着 $name 签名的拍摄凭证，写明是${sources.first { it.origin == Origin.CAPTURED }.meaning}。"
                    active.sources.any { it.ai } -> "文件带着 $name 签名的内容凭证，写明是${active.sources.first { it.ai }.meaning}。"
                    ai.isNotEmpty() -> "文件带着 $name 签名的内容凭证，它的上一个版本或用到的素材写明是${ai.first().meaning}。"
                    else -> "文件带着 $name 签名的内容凭证，里面没有写 AI 生成。"
                },
            support = if (credential.verified) "签名对得上，凭证里的说明没有改过，文件内容也和签名时一样。" else "凭证里写了这些内容，但是${unchecked()}，不能当作核对过。",
            limit =
                when {
                    credential.captured -> "它说明这个文件是相机拍下来的，之后没有改过。对着屏幕或照片翻拍，也能拍出有效的凭证，要看清画面里拍的是什么。"
                    signer?.listed != true -> "签名的证书不在 C2PA 官方信任名单里，只能说明是持有这张证书的一方写的，他是不是 $name 要另外核实。"
                    !credential.current -> "证书已经过期，又没有可信的时间戳，说不准是不是在有效期内签的。"
                    ai.isNotEmpty() -> "它说明文件出自 AI 工具，不说明是谁做的、拿来做什么用。"
                    else -> "没写 AI 不等于没用 AI，凭证只记了签名的一方愿意写的内容。"
                },
            details = details(),
        )
    }

    private fun broken(): EvidenceCard {
        val reasons = listOf(active.signature, active.assertions, credential.content).filter { it.state == State.MISMATCH }.joinToString("，") { it.note }
        val clue = if (!active.refuted && credential.sources.any { it.ai }) "凭证里写的是 AI 生成，可以当作线索，不能当作写明。" else ""
        return EvidenceCard(
            id = "credential-broken",
            basis = Basis.CREDENTIAL,
            observation = "文件带着写有 $name 的内容凭证，但是核对不上：$reasons。",
            support = "说明文件在签名以后改过，或者凭证是从别的文件搬来的。$clue",
            limit = "看不出改了什么、是谁改的。裁剪、压缩、改一下说明文字，也会让凭证对不上。",
            details = details(),
        )
    }

    /** 哪几项没有核对，为什么。 */
    private fun unchecked(): String =
        listOf(active.signature, active.assertions, credential.content).filter { it.state == State.UNCHECKED }.joinToString("，") { it.note }

    private fun details(): List<String> =
        listOf(
            result("签名", active.signature),
            result("凭证里的说明", active.assertions),
            result("文件内容", credential.content),
        ) + signer(active) + listOfNotNull(active.generator.takeIf { it.isNotEmpty() }?.let { FileCards.line("写凭证的软件", it) }) +
            history(active) + credential.earlier.flatMapIndexed { index, statement -> earlier(index + 1, statement) } + "没有查证书是不是被吊销，那需要联网"

    private fun result(name: String, check: Check): String = "$name：${check.state.label}${if (check.note.isEmpty()) "" else "（${check.note}）"}"

    private fun signer(statement: Statement): List<String> {
        val signer = statement.signer ?: return listOf("签名单位：读不出来")
        return listOf(
            "签名单位：${signer.name}，证书由 ${signer.issuer} 签发，${day(signer.from)} 到 ${day(signer.until)} 有效",
            "官方信任名单：证书${if (signer.listed) "在" else "不在"}名单里",
            "签名时间：${statement.stamp?.let { "${day(it.time)}，${if (it.listed) "有时间戳证明" else "但是盖时间戳的机构不在官方名单里"}" } ?: "没有时间戳"}",
        )
    }

    private fun history(statement: Statement): List<String> =
        statement.actions.map { action -> "操作：${listOfNotNull(action.name, action.software, action.source?.let { "${it.code}（${it.meaning}）" }).joinToString("，")}" }.distinct()

    private fun earlier(number: Int, statement: Statement): List<String> {
        val state = if (statement.refuted) "核对不上，不采信" else "签名${statement.signature.state.label}"
        return listOf("之前的版本或素材 $number：${statement.signer?.name ?: "签名单位读不出来"}，$state") + history(statement).map { "之前的版本或素材 $number 的$it" }
    }

    private fun day(time: Instant): String = time.atZone(ZoneId.systemDefault()).toLocalDate().toString()
}
