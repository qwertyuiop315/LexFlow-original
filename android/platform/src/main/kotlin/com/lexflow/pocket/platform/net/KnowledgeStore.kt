package com.lexflow.pocket.platform.net

import com.lexflow.pocket.handoff.ServerAddress
import com.lexflow.pocket.knowledge.KnowledgePack
import com.lexflow.pocket.matter.sha256
import java.io.File
import java.io.InputStream
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable

@Serializable
private data class RemotePack(val version: String, val files: List<RemoteFile>)

@Serializable
private data class RemoteFile(val path: String, val sha256: String)

sealed interface KnowledgeRefresh {
    data object UpToDate : KnowledgeRefresh

    data class Updated(val version: String) : KnowledgeRefresh
}

/** 法规库和办事剧本。安装包里自带一份，离线可用；联网时可以换成更新的版本。 */
class KnowledgeStore(private val asset: (String) -> InputStream, private val directory: File, private val http: MeteredHttp) {
    private val current = MutableStateFlow(installed() ?: bundled())
    val pack: StateFlow<KnowledgePack> get() = current

    /** 下载新版本。每个文件都核对指纹，整包能正常读取之后才替换，中途失败不影响现有的。 */
    suspend fun refresh(server: ServerAddress): KnowledgeRefresh {
        val remote = http.get(server, "/pocket/knowledge", PURPOSE, RemotePack.serializer()) ?: throw ServerException("服务器上没有法规库")
        if (remote.version <= current.value.version) return KnowledgeRefresh.UpToDate
        val files =
            remote.files.filter { SAFE_PATH.matches(it.path) }.associate { file ->
                val content = http.text(server, "/pocket/knowledge/files/${file.path}", PURPOSE)
                if (sha256(content.toByteArray()) != file.sha256) throw ServerException("下载的 ${file.path} 不完整，没有采用")
                file.path to content
            }
        val fresh =
            try {
                KnowledgePack.load { files[it] ?: throw ServerException("新版法规库缺少 $it") }
            } catch (_: RuntimeException) {
                throw ServerException("新版法规库读不通，没有采用")
            }
        withContext(Dispatchers.IO) { install(files) }
        current.value = fresh
        return KnowledgeRefresh.Updated(fresh.version)
    }

    private fun install(files: Map<String, String>) {
        val incoming = directory.resolveSibling("${directory.name}.new").apply { deleteRecursively() }
        files.forEach { (path, content) -> incoming.resolve(path).apply { parentFile?.mkdirs() }.writeText(content) }
        directory.deleteRecursively()
        check(incoming.renameTo(directory)) { "新版法规库没有装好" }
    }

    /** 下载过的版本如果比安装包里的旧（应用升级后会这样），就不再用它。 */
    private fun installed(): KnowledgePack? =
        directory.takeIf { it.isDirectory }?.let { folder ->
            runCatching { KnowledgePack.load { folder.resolve(it).readText() } }.getOrNull()?.takeIf { it.version > bundled().version }
        }

    private fun bundled(): KnowledgePack = KnowledgePack.load { path -> asset("knowledge/$path").use { it.readBytes().decodeToString() } }

    private companion object {
        const val PURPOSE = "更新法规库"
        val SAFE_PATH = Regex("""(?:playbooks/)?[a-z-]+\.json""")
    }
}
