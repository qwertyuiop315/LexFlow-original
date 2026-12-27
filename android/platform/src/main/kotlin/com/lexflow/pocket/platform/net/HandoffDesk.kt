package com.lexflow.pocket.platform.net

import com.lexflow.pocket.handoff.AdvicePacket
import com.lexflow.pocket.handoff.Direction
import com.lexflow.pocket.handoff.Packets
import com.lexflow.pocket.handoff.Pairing
import com.lexflow.pocket.handoff.Sealed
import com.lexflow.pocket.handoff.SealedChannel
import com.lexflow.pocket.handoff.ServerAddress
import com.lexflow.pocket.handoff.restored
import com.lexflow.pocket.matter.Approval
import com.lexflow.pocket.matter.ExternalAction
import com.lexflow.pocket.model.Timestamp
import com.lexflow.pocket.platform.actions.ActionRunner
import com.lexflow.pocket.platform.storage.NoteStore
import com.lexflow.pocket.privacy.AliasBook
import java.security.KeyFactory
import java.security.KeyPair
import java.security.spec.PKCS8EncodedKeySpec
import java.time.Instant
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** 一次移交的存根，加密保存在手机上。凭它才能取回并解开工作台的意见。 */
@Serializable
data class HandoffTicket(
    val matter: String,
    val server: String,
    val session: String,
    val desktopKey: String,
    val phoneKey: String,
    val privateKey: String,
    val token: String,
    val checkCode: String,
    val aliases: AliasBook,
    val sentAt: Timestamp,
    /** 用户比对过，两边屏幕上的核对码一样。 */
    val confirmed: Boolean = false,
    /** 收到的意见，已经换回真名。服务器上的删掉以后，手机上还看得到。 */
    val advice: List<AdvicePacket> = emptyList(),
    /** 用户确认过要带、还没传到的原文件。 */
    val unsent: List<String> = emptyList(),
)

@Serializable
private data class Delivery(@SerialName("phone_key") val phoneKey: String, val sealed: Sealed)

@Serializable
private data class Receipt(@SerialName("phone_token") val phoneToken: String)

@Serializable
private data class SealedAdvice(val advice: List<Sealed>)

/** 手机这一侧的移交。服务器只经手密文，核对码在两边屏幕上比对。 */
class HandoffDesk(
    private val http: MeteredHttp,
    private val notes: NoteStore,
    private val runner: ActionRunner,
    private val clock: () -> Instant,
) {
    /** 发出已经确认过的材料。勾选了的原文件先记下，两边核对过四位数再传。凭证失效时返回空。 */
    suspend fun deliver(approval: Approval, pairing: Pairing, matter: String, aliases: AliasBook): HandoffTicket? =
        runner.perform(approval) { action ->
            val (_, payload, _, files) = action as ExternalAction.HandOff
            val keys = SealedChannel.newKeyPair()
            val channel = SealedChannel.onPhone(pairing.session, keys, pairing.desktopKey)
            val phoneKey = SealedChannel.encode(keys.public)
            val delivery = Delivery(phoneKey, channel.seal(Direction.TO_DESKTOP, payload.toByteArray()))
            val receipt = http.put(pairing.server, "/pocket/handoffs/${pairing.session}/case", PURPOSE, Delivery.serializer() to delivery, Receipt.serializer())
            keep(
                HandoffTicket(
                    matter = matter,
                    server = pairing.server.url,
                    session = pairing.session,
                    desktopKey = pairing.desktopKey,
                    phoneKey = phoneKey,
                    privateKey = SealedChannel.encode(keys.private.encoded),
                    token = receipt.phoneToken,
                    checkCode = channel.checkCode,
                    aliases = aliases,
                    sentAt = clock(),
                    unsent = files,
                ),
            )
        }

    /**
     * 逐个传还没传到的原文件，[original] 按材料编号取出原件。传到一份记一份，断了可以接着传。
     *
     * 脸和声音没法打码，所以要等用户比对过核对码，确定只有那台电脑能打开，才离开手机。
     */
    suspend fun sendFiles(ticket: HandoffTicket, original: suspend (String) -> ByteArray): HandoffTicket {
        check(ticket.confirmed) { "还没有比对核对码" }
        val server = checkNotNull(ServerAddress.parse(ticket.server)) { "存根里的地址不对" }
        val channel = SealedChannel.onPhone(ticket.session, ticket.keys(), ticket.desktopKey)
        return ticket.unsent.fold(ticket) { latest, id ->
            http.upload(server, "/pocket/handoffs/${ticket.session}/files/$id", "传加密后的原文件", channel.sealFile(id, original(id)), ticket.token)
            keep(latest.copy(unsent = latest.unsent - id))
        }
    }

    suspend fun ticket(matter: String): HandoffTicket? = notes.get(key(matter), HandoffTicket.serializer())

    /** 还没结束的全部移交。 */
    suspend fun tickets(): List<HandoffTicket> = notes.all(key(""), HandoffTicket.serializer())

    /** 用户比对过核对码，两边一样。 */
    suspend fun matched(ticket: HandoffTicket): HandoffTicket = keep(ticket.copy(confirmed = true))

    /** 取回新的意见，解密并把占位符换回真名，接在存根里已有的后面。 */
    suspend fun collect(ticket: HandoffTicket): HandoffTicket {
        val server = checkNotNull(ServerAddress.parse(ticket.server)) { "存根里的地址不对" }
        val sealed = http.get(server, "/pocket/handoffs/${ticket.session}/advice", PURPOSE, SealedAdvice.serializer(), ticket.token)?.advice.orEmpty()
        val channel = SealedChannel.onPhone(ticket.session, ticket.keys(), ticket.desktopKey)
        val fresh = sealed.drop(ticket.advice.size).map { Packets.decodeAdvice(channel.open(Direction.TO_PHONE, it)).restored(ticket.aliases) }
        return if (fresh.isEmpty()) ticket else keep(ticket.copy(advice = ticket.advice + fresh))
    }

    /** 不再需要复核时，服务器上的密文和本机的存根一起删掉。对方先结束了，或者已经过期，也算删好。 */
    suspend fun close(ticket: HandoffTicket) {
        try {
            ServerAddress.parse(ticket.server)?.let { http.delete(it, "/pocket/handoffs/${ticket.session}", PURPOSE, ticket.token) }
        } catch (failed: ServerException) {
            if (!failed.gone) throw failed
        }
        notes.delete(key(ticket.matter))
    }

    /** 删事情时用。连不上服务器也不耽误删本机的，服务器上的密文到期会自己删。 */
    suspend fun withdraw(ticket: HandoffTicket) =
        try {
            close(ticket)
        } catch (_: ServerException) {
            notes.delete(key(ticket.matter))
        }

    private suspend fun keep(ticket: HandoffTicket): HandoffTicket = ticket.also { notes.put(key(it.matter), HandoffTicket.serializer(), it) }

    private fun HandoffTicket.keys(): KeyPair {
        val private = KeyFactory.getInstance("EC").generatePrivate(PKCS8EncodedKeySpec(SealedChannel.decode(privateKey)))
        return KeyPair(SealedChannel.decodePublicKey(phoneKey), private)
    }

    private fun key(matter: String) = "handoff/$matter"

    private companion object {
        const val PURPOSE = "交给工作台"
    }
}
