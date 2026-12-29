package com.tradebot0.nativeapp.data

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.MediaType.Companion.toMediaType
import okio.Buffer
import java.io.IOException
import java.util.concurrent.TimeUnit

const val USER_AGENT = "TradeBot0-Android/4.1"

/** A server said no. body: what it wrote, retryAfter: how long it wants us to wait. */
class HttpError(val status: Int, val body: String, val retryAfter: String? = null) : IOException("HTTP $status")

/** The way out to the network. Tests put their own in its place. */
interface Http {
    /** Fetches a text. Throws an IOException when there is none, or it is longer than allowed. */
    fun get(url: String, headers: Map<String, String> = emptyMap(), timeoutMs: Long = 6000, most: Long = 8L shl 20): String

    /** Sends JSON. onLine hears every line of the answer as it comes; without it the whole answer is returned. quietMs: so long may the server say nothing at all. */
    fun post(url: String, json: String, headers: Map<String, String>, timeoutMs: Long, quietMs: Long = timeoutMs, onLine: ((String) -> Unit)? = null): String
}

class OkHttp : Http {
    val client: OkHttpClient = OkHttpClient.Builder().connectTimeout(4, TimeUnit.SECONDS).followRedirects(true).build()

    override fun get(url: String, headers: Map<String, String>, timeoutMs: Long, most: Long): String {
        val request = Request.Builder().url(url).header("User-Agent", USER_AGENT).apply { headers.forEach { (k, v) -> header(k, v) } }.build()
        within(timeoutMs, redirects = "x-goog-api-key" !in headers).newCall(request).execute().use { response ->
            val source = (response.body ?: throw IOException("no answer")).source()
            val whole = Buffer()
            while (source.read(whole, 65536) != -1L) if (whole.size > most) throw IOException("the answer is too long")
            val text = whole.readUtf8()
            if (!response.isSuccessful) throw HttpError(response.code, text, response.header("Retry-After"))
            return text
        }
    }

    override fun post(url: String, json: String, headers: Map<String, String>, timeoutMs: Long, quietMs: Long, onLine: ((String) -> Unit)?): String {
        val request = Request.Builder().url(url).header("User-Agent", USER_AGENT).apply { headers.forEach { (k, v) -> header(k, v) } }
            .post(json.toRequestBody("application/json".toMediaType())).build()
        within(timeoutMs, redirects = false, quietMs).newCall(request).execute().use { response ->
            val body = response.body ?: throw IOException("no answer")
            if (response.code != 200) throw HttpError(response.code, body.string(), response.header("Retry-After"))
            if (onLine == null) return body.string()
            generateSequence { body.source().readUtf8Line() }.forEach(onLine)
            return ""
        }
    }

    /** A key is never sent on to where a server points. */
    private fun within(timeoutMs: Long, redirects: Boolean, quietMs: Long = timeoutMs) =
        client.newBuilder().callTimeout(timeoutMs + 5000, TimeUnit.MILLISECONDS).readTimeout(quietMs, TimeUnit.MILLISECONDS).followRedirects(redirects).build()
}
