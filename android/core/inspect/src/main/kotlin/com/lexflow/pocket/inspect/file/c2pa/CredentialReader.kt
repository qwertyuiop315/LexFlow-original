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
        val family = family(Manifest(manifests.last()))
        val statements = linkedMapOf<Member, Statement>()
        for (member in family) statements[member] = state(member, statements)
        return Credential(statements.values.first(), statements.values.drop(1), content(family), now)
    }

    /** 一份清单。[user] 是用到它的那一份，[ingredient] 是那一份里对它的记载；说明文件自己的那一份没有这两样。 */
    private class Member(val manifest: Manifest, val user: Member?, val ingredient: Ingredient?) {
        /** 是文件之前的某个版本，不是拼进来的素材。 */
        val version: Boolean = user == null || user.version && ingredient?.parent == true
    }

    /** 从现在这一份出发，把它一路用到的清单都找出来。每份只看一次，互相指着也不会绕圈。 */
    private fun family(active: Manifest): List<Member> {
        val byLabel = manifests.groupBy { it.label }
        val found = linkedMapOf(active.label to Member(active, null, null))
        val waiting = ArrayDeque(found.values)
        while (waiting.isNotEmpty()) {
            val user = waiting.removeFirst()
            for (ingredient in user.manifest.ingredients) {
                val label = ingredient.manifest?.manifest ?: continue
                if (label in found) continue
                val manifest = byLabel[label]?.singleOrNull()?.let(::Manifest) ?: continue
                found[label] = Member(manifest, user, ingredient).also(waiting::add)
            }
        }
        return found.values.toList()
    }

    /** 是不是用到它的那一份当时看到的样子。那一份自己都信不过，它记的哈希也就不作数，一路往下都不信。 */
    private fun linked(member: Member, before: Map<Member, Statement>, signature: Check): Check {
        val (user, ingredient) = (member.user ?: return Check.MATCH) to checkNotNull(member.ingredient)
        if (before.getValue(user).refuted) return Check.mismatch("用到它的那一份自己就对不上")
        val whole = ingredient.manifest?.let { it.hash.contentEquals(member.manifest.box.digest(it.algorithm)) } ?: false
        // 只记了签名的哈希时，签名还得真的管得住声明，不然声明可以换掉。
        val signed = signature == Check.MATCH && ingredient.signature?.let { it.hash.contentEquals(member.manifest.find(it)?.digest(it.algorithm)) } ?: false
        return if (whole || signed) Check.MATCH else Check.mismatch("和用到它的那一份里记的哈希对不上")
    }

    /** [before] 是已经核对过的几份，用到它的那一份一定在里面。 */
    private fun state(member: Member, before: Map<Member, Statement>): Statement {
        val manifest = member.manifest
        val cose = try {
            Cose(manifest.signature)
        } catch (_: IOException) {
            null
        } catch (_: GeneralSecurityException) {
            null
        }
        val stamp = cose?.stamp(manifest.claimBytes, trust.timeStampers)
        val signature = cose?.verify(manifest.claimBytes) ?: Check.unchecked("读不懂签名或证书")
        val link = linked(member, before, signature)
        return Statement(
            generator = manifest.generator,
            signer = cose?.let { signer(it, stamp?.takeIf(Stamp::listed)?.time ?: now) },
            stamp = stamp,
            signature = signature,
            assertions = if (link == Check.MATCH) assertions(manifest, removed(manifest, before)) else link,
            actions = manifest.actions,
            sources = (manifest.actions.mapNotNull { it.source } + manifest.ingredients.mapNotNull { it.source }).distinct(),
        )
    }

    private fun signer(cose: Cose, at: Instant): Signer {
        val certificate = cose.chain.first()
        val from = certificate.notBefore.toInstant()
        val until = certificate.notAfter.toInstant()
        // 在不在名单里和过没过期是两回事：过期的证书按它有效的时候去查名单。
        val listed = trust.signers.covers(cose.chain, TrustList.SIGNING, at.coerceIn(from, maxOf(from, until)))
        return Signer(Der.name(certificate.subjectX500Principal), Der.name(certificate.issuerX500Principal), from, until, listed)
    }

    /**
     * 后来的版本按规定删掉了 [manifest] 里的哪几条说明。
     *
     * 只听已经核对过、签名和说明都对得上的那几份的，谁也不能说自己的哪一条删掉了：
     * 不然往凭证里塞一份假清单，写上「都删掉了」，就能把真凭证的说明换个遍。
     * 做过什么操作、文件内容的哈希，规范（6.8）本来就不许删。
     */
    private fun removed(manifest: Manifest, before: Map<Member, Statement>): Set<List<String>> =
        before.filterValues { it.signature.state == State.MATCH && it.assertions.state == State.MATCH }.keys
            .flatMap { it.manifest.redacted }
            .filter { link -> link.manifest == manifest.label && KEPT.none { link.inside.lastOrNull().orEmpty().startsWith(it) } }
            .map { it.inside }
            .toSet()

    /** 声明里登记的每条断言都要在，哈希都要对得上，也不能多出没登记的。按规定 [removed] 的不算缺，但也不能还留着内容。 */
    private fun assertions(manifest: Manifest, removed: Set<List<String>>): Check {
        manifest.undeclared.firstOrNull()?.let { return Check.mismatch("多出一条没有签名的说明：$it") }
        for (link in manifest.links) {
            val name = link.inside.lastOrNull().orEmpty()
            val box = manifest.find(link)
            if (link.inside in removed) {
                if (box == null || box.blank) continue
                return Check.mismatch("写着已经删掉的说明还在：$name")
            }
            if (box == null) return Check.mismatch("少了一条说明：$name")
            val hash = box.digest(link.algorithm) ?: return Check.unknownHash(link.algorithm)
            if (!hash.contentEquals(link.hash)) return Check.mismatch("这条说明被改过：$name")
        }
        return Check.MATCH
    }

    /** 补充说明的清单自己不带内容哈希，要沿着「上一个版本」往回找到带的那一份。 */
    private fun content(family: List<Member>): Check {
        val holder = family.firstOrNull { it.version && !it.manifest.update } ?: return Check.unchecked("凭证里没有这个文件内容的哈希")
        val blocks = contents.storeBlocks
        // 凭证占的地方不参与核对，拆成几处的话，夹在中间的东西就没人管了。
        if (blocks.zipWithNext().any { (one, next) -> one.end != next.start }) return Check.mismatch("凭证被拆成了几处，中间夹着没有签名的内容")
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
        val KEPT = listOf("c2pa.actions", "c2pa.hash.")
    }
}
