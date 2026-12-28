package com.lexflow.pocket.platform.net

import com.lexflow.pocket.handoff.ServerAddress
import com.lexflow.pocket.platform.storage.OutboundLedger
import java.io.IOException
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicLong
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.SerializationStrategy
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.Call
import okhttp3.EventListener
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response

/** 服务器没有按预期完成。[message] 直接给用户看。[status] 为空说明根本没连上。 */
class ServerException(message: String, val status: Int? = null) : IOException(message) {
    /** 要找的内容已经不在了。 */
    val gone: Boolean get() = status == NOT_FOUND

    internal companion object {
        const val NOT_FOUND = 404
    }
}

/**
 * 应用唯一的联网出口。
 *
 * 每次请求都要说明用途，收发多少字节、花了多久都会记进账本，
 * 用户能看到流量用在哪里，测试文档里的流量数据也从这里来。
 */
class MeteredHttp(private val ledger: OutboundLedger) {
    private class Meter : EventListener() {
        val sent = AtomicLong()
        val received = AtomicLong()

        override fun requestHeadersEnd(call: Call, request: Request) {
            sent.addAndGet(request.headers.byteCount())
        }

        override fun requestBodyEnd(call: Call, byteCount: Long) {
            sent.addAndGet(byteCount)
        }

        override fun responseHeadersEnd(call: Call, response: Response) {
            received.addAndGet(response.headers.byteCount())
        }

        override fun responseBodyEnd(call: Call, byteCount: Long) {
            received.addAndGet(byteCount)
        }
    }

    private val client =
        OkHttpClient.Builder()
            .connectTimeout(CONNECT_SECONDS, TimeUnit.SECONDS)
            .callTimeout(CALL_SECONDS, TimeUnit.SECONDS)
            // 不跟着跳到别的地址，避免内容被带去没确认过的地方。
            .followRedirects(false)
            .followSslRedirects(false)
            .build()

    suspend fun <T> get(server: ServerAddress, path: String, purpose: String, result: DeserializationStrategy<T>, token: String? = null): T? =
        call(request(server, path, token).build(), purpose)?.let { decode(result, it) }

    suspend fun <B, T> put(
        server: ServerAddress,
        path: String,
        purpose: String,
        body: Pair<SerializationStrategy<B>, B>,
        result: DeserializationStrategy<T>,
        token: String? = null,
        method: String = "PUT",
    ): T {
        val content = JSON.encodeToString(body.first, body.second).toRequestBody(JSON_TYPE)
        val answer = call(request(server, path, token).method(method, content).build(), purpose)
        return decode(result, answer ?: throw ServerException("服务器没有返回内容"))
    }

    /** 地址填错时，对面可能是别的网站，回来的不是我们要的内容。 */
    private fun <T> decode(result: DeserializationStrategy<T>, answer: String): T =
        try {
            JSON.decodeFromString(result, answer)
        } catch (_: IllegalArgumentException) {
            throw ServerException("服务器返回的内容不对，请检查地址")
        }

    /** 传一段二进制内容，如加密后的原文件。 */
    suspend fun upload(server: ServerAddress, path: String, purpose: String, content: ByteArray, token: String) {
        call(request(server, path, token).put(content.toRequestBody(BINARY_TYPE)).build(), purpose)
    }

    suspend fun text(server: ServerAddress, path: String, purpose: String): String =
        call(request(server, path, token = null).build(), purpose) ?: throw ServerException("服务器没有返回内容")

    suspend fun delete(server: ServerAddress, path: String, purpose: String, token: String) {
        call(request(server, path, token).delete().build(), purpose)
    }

    private fun request(server: ServerAddress, path: String, token: String?): Request.Builder =
        Request.Builder().url(server.url + path).apply { token?.let { header("Authorization", "Bearer $it") } }

    /** 没有内容（204）时返回空。 */
    private suspend fun call(request: Request, purpose: String): String? =
        withContext(Dispatchers.IO) {
            val meter = Meter()
            val started = System.nanoTime()
            var succeeded = false
            try {
                client.newBuilder().eventListener(meter).build().newCall(request).execute().use { response ->
                    val text = response.body.string()
                    if (!response.isSuccessful) throw ServerException(explain(response.code, text), response.code)
                    succeeded = true
                    text.takeIf { response.code != NO_CONTENT }
                }
            } catch (problem: IOException) {
                throw problem as? ServerException ?: ServerException("连不上服务器，请检查网络和地址")
            } finally {
                ledger.recordTraffic(purpose, meter.sent.get(), meter.received.get(), (System.nanoTime() - started) / NANOS, succeeded)
            }
        }

    private fun explain(status: Int, body: String): String =
        runCatching { (JSON.parseToJsonElement(body) as JsonObject).getValue("detail").jsonPrimitive.content }.getOrNull()
            ?: "服务器没有处理成功（$status）"

    private companion object {
        const val CONNECT_SECONDS = 10L

        /** 带原文件时一次要传几十 MB，移动网络下给够时间。 */
        const val CALL_SECONDS = 180L
        const val NO_CONTENT = 204
        const val NANOS = 1_000_000L
        val JSON_TYPE = "application/json; charset=utf-8".toMediaType()
        val BINARY_TYPE = "application/octet-stream".toMediaType()
        val JSON = Json { ignoreUnknownKeys = true }
    }
}
