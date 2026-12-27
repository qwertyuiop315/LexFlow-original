package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.file.Origin
import com.lexflow.pocket.inspect.file.SourceType
import java.time.Instant

/** 签名的是谁。[listed] 表示他的证书能连到 C2PA 官方信任名单上。 */
internal data class Signer(val name: String, val issuer: String, val from: Instant, val until: Instant, val listed: Boolean)

/** 一份清单核对下来的结果。 */
internal class Statement(
    val generator: String,
    val signer: Signer?,
    /** 可信时间戳写的签名时间。没有就只能拿现在的时间去看证书过没过期。 */
    val signedAt: Instant?,
    val signature: Check,
    val assertions: Check,
    val actions: List<Action>,
    val sources: List<SourceType>,
) {
    val intact: Boolean get() = signature.state == State.MATCH && assertions.state == State.MATCH
}

/**
 * 文件里的内容凭证（C2PA）。
 *
 * [active] 是说明这个文件的那一份；[earlier] 是它用到的素材和之前几个版本带的凭证。
 * 三件事分开核对：签名对不对、说明有没有被改、文件内容和签名时是不是一样。
 */
internal class Credential(val active: Statement, val earlier: List<Statement>, val content: Check, private val now: Instant) {
    private val checks = listOf(active.signature, active.assertions, content)

    /** 有一项对不上，凭证说的话就不能算在这个文件头上：可能是改过，也可能是从别处搬来的。 */
    val broken: Boolean = checks.any { it.state == State.MISMATCH }
    val verified: Boolean = checks.all { it.state == State.MATCH }

    /** 前几个版本的凭证要自己也对得上，才采信它写的来源。 */
    val sources: List<SourceType> = (active.sources + earlier.filter { it.intact }.flatMap { it.sources }).distinct()

    val current: Boolean = active.signer?.let { (active.signedAt ?: now) in it.from..it.until } ?: false

    /** 名单里的机构签的、由相机直接写下的，才算拍摄凭证。自己给自己签的证书谁都能做。 */
    val captured: Boolean =
        verified && current && active.signer?.listed == true && active.actions.any { it.name == "c2pa.created" && it.source in CAMERA } &&
            active.actions.all { it.name in HARMLESS } && sources.none { it.ai }

    private companion object {
        val CAMERA = setOf(SourceType.CAPTURE, SourceType.COMPUTATIONAL)

        /** 除了「创建」，其余都是规范里写明不改动画面内容的动作（18.15.2 的 non-editorial）。 */
        val HARMLESS =
            setOf("c2pa.created", "c2pa.opened", "c2pa.published", "c2pa.repackaged", "c2pa.transcoded", "c2pa.converted", "c2pa.resized.proportional")
    }
}
