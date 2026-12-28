package com.lexflow.pocket.inspect.file.c2pa

import com.lexflow.pocket.inspect.file.BadFile
import com.lexflow.pocket.inspect.file.SourceType

/** 凭证里记的一步操作。[software] 是做这一步用的软件，[source] 是写明的来源类型。 */
internal data class Action(val name: String, val software: String?, val source: SourceType?)

/** 指向凭证内部某个盒子的地址，连同那个盒子当时的哈希。 */
internal class Link(value: Any?, defaultAlgorithm: String?) {
    val url = value.text("url").orEmpty()
    val hash = value.bytes("hash")
    val algorithm = value.text("alg") ?: defaultAlgorithm

    /** 地址写成 `self#jumbf=/c2pa/清单/c2pa.assertions/断言`，前两节可以省掉，表示就在本清单里。 */
    private val path = url.substringAfter("jumbf=").split('/').filter { it.isNotEmpty() }
    val manifest: String? = if (path.firstOrNull() == "c2pa") path.getOrNull(1) else null
    val inside: List<String> = if (manifest == null) path else path.drop(2)
}

/** 一份用到的素材。它自己带的凭证也收在同一个清单库里，由 [manifest] 指过去。 */
internal class Ingredient(body: Any?, defaultAlgorithm: String?) {
    val parent = body.text("relationship") == "parentOf"
    val source = body.text("digitalSourceType")?.let(SourceType::of)
    val manifest = (body["activeManifest"] ?: body["c2pa_manifest"])?.let { Link(it, defaultAlgorithm) }

    /** 素材的凭证后来可能按规定删掉了一部分，整份的哈希就变了，这时改用它的签名来核对。 */
    val signature = body["claimSignature"]?.let { Link(it, defaultAlgorithm) }
}

/** 清单库里的一份清单：一份声明、声明的签名和若干条断言。 */
internal class Manifest(val box: Jumbf) {
    val label: String get() = box.label

    /** 更新清单只补充说明，没有改动内容，所以自己不带内容的哈希。 */
    val update: Boolean get() = box.kind == "c2um"

    val claimBytes: ByteArray = only("c2cl").content("cbor") ?: throw BadFile("凭证里没有声明")
    val signature: ByteArray get() = only("c2cs").content("cbor") ?: throw BadFile("凭证里没有签名")
    private val claim = Cbor.decode(claimBytes)

    /** 断言从这个盒子里读，核对时按名字找，名字不对就成了读的是一份、核对的是另一份。 */
    private val store = only("c2as").also { if (it.label != "c2pa.assertions") throw BadFile("凭证缺了必要的部分") }

    val algorithm = claim.text("alg")
    val redacted: List<Link> = claim.list("redacted_assertions").map { Link(mapOf("url" to it), algorithm) }

    /** 第一版声明把断言列在 `assertions` 里，第二版分成自己写的和别处收集来的两组。 */
    val links: List<Link> = listOf("assertions", "created_assertions", "gathered_assertions").flatMap(claim::list).map { Link(it, algorithm) }

    /** 断言盒里有、声明里却没登记的，是签名管不到的内容。 */
    val undeclared: List<String> get() = store.boxes.map { it.label } - links.mapNotNull { it.inside.lastOrNull() }.toSet()

    val generator: String =
        (claim["claim_generator_info"].let { (it as? List<*>)?.firstOrNull() ?: it } ?: claim).run { listOfNotNull(text("name") ?: text("claim_generator"), text("version")) }.joinToString(" ")

    val actions: List<Action> =
        bodies("c2pa.actions").flatMap { body ->
            body.list("actions").map { action ->
                val agent = action["softwareAgent"] ?: action.number("softwareAgentIndex")?.let { body.list("softwareAgents").getOrNull(it.toInt()) }
                Action(action.text("action").orEmpty(), agent as? String ?: agent.text("name"), action.text("digitalSourceType")?.let(SourceType::of))
            }
        }

    val ingredients: List<Ingredient> = bodies("c2pa.ingredient").map { Ingredient(it, algorithm) }

    /** 按地址在本清单里找盒子。 */
    fun find(link: Link): Jumbf? = if (link.manifest == null || link.manifest == label) link.inside.fold(box as Jumbf?) { at, name -> at?.find(name) } else null

    /** 某一种断言。同一种有好几条时，标签后面跟着 `__1` 这样的序号；新版格式跟着 `.v2`。 */
    fun assertions(kind: String): List<Jumbf> = store.boxes.filter { it.label.substringBefore("__").replace(VERSION, "") == kind }

    private fun bodies(kind: String): List<Any?> = assertions(kind).mapNotNull { it.content("cbor") }.map(Cbor::decode)

    private fun only(kind: String): Jumbf = box.boxes.singleOrNull { it.kind == kind } ?: throw BadFile("凭证缺了必要的部分")

    private companion object {
        val VERSION = Regex("""\.v\d+$""")
    }
}
