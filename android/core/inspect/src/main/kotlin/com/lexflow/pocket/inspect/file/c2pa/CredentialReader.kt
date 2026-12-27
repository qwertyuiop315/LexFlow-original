package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.Block
import com.lexflow.pocket.inspect.file.Contents
import com.lexflow.pocket.inspect.file.FileFormat
import java.io.IOException
import java.security.GeneralSecurityException
import java.time.Instant

/** 按 C2PA 规范 2.5 第 15 章核对文件里的内容凭证。全部在本机做，不联网。 */
internal class CredentialReader(
    private val source: ByteSource,
    private val format: FileFormat,
    private val contents: Contents,
    private val trust: TrustLists,
    private val now: Instant,
) {
    /** 清单库里的清单按先后排着，最后一份说的是现在这个文件。 */
    private val manifests = contents.stores.flatMap { Jumbf.parse(it).boxes }.filter { it.kind in KINDS }.also { if (it.size > MOST_MANIFESTS) throw BadFile("凭证太多") }

    fun read(): Credential? {
        if (manifests.isEmpty()) return null
        val active = Manifest(manifests.last())
        val family = family(active)
        val redacted = family.flatMap { it.manifest.redacted }
        val statements = family.map { state(it, redacted) }
        return Credential(statements.first(), statements.drop(1), content(family), now)
    }

    /** 一份清单，和用到它的那一份里记着的地址和哈希。 */
    private class Member(val manifest: Manifest, val link: Check, val parent: Boolean)

    /** 从现在这一份出发，把它一路用到的清单都找出来。每份只看一次，互相指着也不会绕圈。 */
    private fun family(active: Manifest): List<Member> {
        val byLabel = manifests.groupBy { it.label }
        val found = linkedMapOf(active.label to Member(active, Check.MATCH, parent = true))
        val waiting = ArrayDeque(listOf(active))
        while (waiting.isNotEmpty()) {
            val user = waiting.removeFirst()
            for (ingredient in user.ingredients) {
                val link = ingredient.manifest ?: continue
                val label = link.manifest ?: continue
                if (label in found) continue
                val manifest = byLabel[label]?.singleOrNull()?.let(::Manifest) ?: continue
                found[label] = Member(manifest, linked(manifest, ingredient), ingredient.parent && found.getValue(user.label).parent)
                waiting += manifest
            }
        }
        return found.values.toList()
    }

    private fun linked(manifest: Manifest, ingredient: Ingredient): Check {
        val whole = ingredient.manifest?.let { it.hash.contentEquals(manifest.box.digest(it.algorithm)) } ?: false
        val signature = ingredient.signature?.let { it.hash.contentEquals(manifest.find(it)?.digest(it.algorithm)) } ?: false
        return if (whole || signature) Check.MATCH else Check.mismatch("和用到它的那一份里记的哈希对不上")
    }

    private fun state(member: Member, redacted: List<Link>): Statement {
        val manifest = member.manifest
        val cose = try {
            Cose(manifest.signature)
        } catch (_: IOException) {
            null
        } catch (_: GeneralSecurityException) {
            null
        }
        val signedAt = cose?.signedAt(manifest.claimBytes, trust.timeStampers)
        return Statement(
            generator = manifest.generator,
            signer = cose?.let { signer(it, signedAt) },
            signedAt = signedAt,
            signature = cose?.verify(manifest.claimBytes) ?: Check.unchecked("读不懂签名或证书"),
            assertions = if (member.link == Check.MATCH) assertions(manifest, redacted) else member.link,
            actions = manifest.actions,
            sources = (manifest.actions.mapNotNull { it.source } + manifest.ingredients.mapNotNull { it.source }).distinct(),
        )
    }

    private fun signer(cose: Cose, signedAt: Instant?): Signer {
        val certificate = cose.chain.first()
        val from = certificate.notBefore.toInstant()
        val until = certificate.notAfter.toInstant()
        // 在不在名单里和过没过期是两回事：过期的证书按它有效的时候去查名单。
        val listed = trust.signers.covers(cose.chain, TrustList.SIGNING, (signedAt ?: now).coerceIn(from, maxOf(from, until)))
        return Signer(Der.name(certificate.subjectX500Principal), Der.name(certificate.issuerX500Principal), from, until, listed)
    }

    /** 声明里登记的每条断言都要在，哈希都要对得上，也不能多出没登记的。后来按规定删掉的不算缺。 */
    private fun assertions(manifest: Manifest, redacted: List<Link>): Check {
        manifest.undeclared.firstOrNull()?.let { return Check.mismatch("多出一条没有签名的说明：$it") }
        val removed = redacted.filter { it.manifest == manifest.label }.map { it.inside }
        for (link in manifest.links) {
            if (link.inside in removed) continue
            val name = link.inside.lastOrNull().orEmpty()
            val box = manifest.find(link) ?: return Check.mismatch("少了一条说明：$name")
            val hash = box.digest(link.algorithm) ?: return Check.unchecked("用的是不认识的哈希算法 ${link.algorithm}")
            if (!hash.contentEquals(link.hash)) return Check.mismatch("这条说明被改过：$name")
        }
        return Check.MATCH
    }

    /** 补充说明的清单自己不带内容哈希，要沿着「上一个版本」往回找到带的那一份。 */
    private fun content(family: List<Member>): Check {
        val holder = family.firstOrNull { it.parent && !it.manifest.update } ?: return Check.unchecked("凭证里没有这个文件内容的哈希")
        val blocks = contents.storeBlocks
        val store = Block("C2PA", blocks.first().start, blocks.last().end - blocks.first().start)
        return try {
            Binding(source, format, store).check(holder.manifest, updated = holder !== family.first())
        } catch (_: IOException) {
            Check.unchecked("文件不完整，没有核对完")
        }
    }

    private companion object {
        /** 标准清单、更新清单和旧版的标准清单。压缩过的清单（c2cm）还不会读。 */
        val KINDS = setOf("c2ma", "c2um", "c2md")
        const val MOST_MANIFESTS = 200
    }
}
