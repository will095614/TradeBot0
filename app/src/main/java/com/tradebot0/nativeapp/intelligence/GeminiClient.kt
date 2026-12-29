package com.tradebot0.nativeapp.intelligence

import com.tradebot0.nativeapp.data.Http
import com.tradebot0.nativeapp.data.HttpError
import com.tradebot0.nativeapp.data.Json
import com.tradebot0.nativeapp.data.at
import com.tradebot0.nativeapp.data.list
import com.tradebot0.nativeapp.data.number
import java.io.IOException
import java.io.InterruptedIOException
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.random.Random

/** Google said no. kind: "key", "quota", "model", "busy" or "other". delay: how many seconds it wants us to wait. */
class Refused(val kind: String, val status: Int, val delay: Double = 0.0) : Exception("HTTP $status ($kind)")

/** What an error of Google means. */
fun refusal(status: Int, body: String, retryAfter: String? = null): Refused {
    fun seconds(delay: Any?) = Regex("""\s*(\d+(?:\.\d+)?)s?\s*""").matchEntire(delay?.toString() ?: "")?.groupValues?.get(1)?.toDouble() ?: 0.0
    val text = body.lowercase()
    if (status == 401 || status == 403 || "api_key_invalid" in text || "api key not valid" in text) return Refused("key", status)
    if (status == 429 || status == 402) {
        val answer = try { Json.parse(body) } catch (_: Json.Broken) { null }
        val delay = (answer.at("error", "details").list().map { seconds(it.at("retryDelay")) } + seconds(retryAfter)).max()
        val forLong = status == 402 || delay >= 3600.0 || Regex("per.?day|daily|credit|spending cap").containsMatchIn(text)
        return Refused(if (forLong) "quota" else "busy", status, delay)
    }
    if (status == 502 || status == 503) return Refused("busy", status, seconds(retryAfter))
    return Refused(if (status == 400 || status == 404) "model" else "other", status)
}

/** What the model wrote, without its thoughts. A part of a stream looks the same as a whole answer. */
internal fun textOf(answer: Any?): String =
    answer.at("candidates", 0, "content", "parts").list().filter { it.at("thought") != true }.joinToString("") { it.at("text") as? String ?: "" }

/** The JSON object in an answer. The model may put words or a code fence around it. */
fun readJson(text: String): Map<*, *>? {
    val start = text.indexOf('{')
    val end = text.lastIndexOf('}')
    return if (start !in 0 until end) null else try { Json.parse(text.substring(start, end + 1)) as? Map<*, *> } catch (_: Json.Broken) { null }
}

/**
 * The way to Google Gemini: one question, one answer. Without a key nothing is ever sent. Safe to use from several threads.
 *
 * Each model has its own free requests. While those of the chosen one are used up, the light one answers. Google is not
 * asked again for what it has just refused: without that memory, one used-up quota turns into thousands of rejected requests.
 * Nobody waits for a model that is busy or says nothing while the other one could answer.
 */
class GeminiClient(private val http: Http, key: String = "", model: String = DEFAULT_MODEL, private val clock: () -> Double = { System.nanoTime() / 1e9 }) {
    @Volatile private var apiKey = cleanKey(key)
    @Volatile var model = model
        private set
    @Volatile var online = false // the last request to Google went well
    @Volatile var trouble = "" // "quota" or "connection": why the news are not read
        private set
    @Volatile var requests = 0
        private set
    @Volatile var failed = 0
        private set
    @Volatile var tokens = 0L
        private set

    /** How long one model is left alone, how often in a row it refused, and whether somebody is trying it again. */
    private class Pause(var until: Double = 0.0, var streak: Int = 0, var probing: Boolean = false)

    private val pauses = HashMap<String, Pause>()
    private val stopped = CountDownLatch(1)

    val hasKey: Boolean get() = apiKey.isNotEmpty()

    /** Nothing new is asked any more, and nobody waits any longer. */
    fun stop() {
        stopped.countDown()
        online = false
    }

    /** Goes on with another key or model. What the earlier one ran into is forgotten. */
    @Synchronized
    fun use(key: String? = null, model: String? = null) {
        if (key != null) {
            apiKey = cleanKey(key)
            online = online && hasKey
        }
        if (model != null) this.model = model
        pauses.clear()
        trouble = ""
    }

    // --- Which model may be asked ---------------------------------------------------------

    private fun models() = listOf(model, LIGHT_MODEL).distinct()

    @Synchronized
    private fun pauseLeft(model: String): Double = pauses[model]?.let { max(0.0, it.until - clock()) } ?: 0.0

    /** Seconds until any model may be asked again; 0 means now. */
    fun waitLeft(): Double = models().minOf(::pauseLeft)

    /** The model that answers now. */
    val modelInUse: String get() = models().firstOrNull { pauseLeft(it) == 0.0 } ?: model

    /** False while this model is left alone. After that, one question at a time finds out whether it answers again. */
    @Synchronized
    private fun admit(model: String, timeout: Double): Boolean {
        val pause = pauses[model] ?: return true
        if (clock() < pause.until) return false
        pause.probing = true
        pause.until = clock() + timeout
        return true
    }

    @Synchronized
    private fun leaveAlone(model: String, kind: String, delay: Double) {
        val pause = pauses.getOrPut(model) { Pause() }
        if (clock() < pause.until && !pause.probing) return // a question that ran at the same time was faster
        pause.until = clock() + min(LONGEST_PAUSE, max(PAUSE.getValue(kind) * 2.0.pow(min(pause.streak, 6)), delay))
        pause.streak++
        pause.probing = false
    }

    // --- Talking to Google --------------------------------------------------------------------

    /** Asks Google whether a key works, which costs nothing. null when it does, or the reason for the user. It says nothing about how many requests are left. */
    fun check(key: String = apiKey): String? {
        val clean = cleanKey(key)
        if (clean.length < 8 || clean.any { it.code > 126 }) return "This does not look like a key from Google"
        try {
            http.get("$BASE_URL/$model", mapOf("x-goog-api-key" to clean), timeoutMs = 4000)
            return null
        } catch (e: HttpError) {
            val no = refusal(e.status, e.body, e.retryAfter)
            return when (no.kind) {
                "model" -> { leaveAlone(model, "model", 0.0); null } // the key is good, only this model is not there: the light one will answer
                "key" -> "Google does not accept this key"
                "quota" -> "This key has no requests left right now. Try again later"
                "busy" -> "Google is busy right now. Try again in a minute"
                else -> "Google answered with an error (HTTP ${no.status})"
            }
        } catch (_: IOException) {
            return "Google cannot be reached. Check your connection"
        }
    }

    /** Finds out whether Gemini can be used now. */
    fun goOnline(): Boolean {
        online = hasKey && stopped.count > 0 && check() == null
        if (hasKey && !online) trouble = "connection" else if (trouble == "connection") trouble = ""
        return online
    }

    /** Asks for a JSON object. null when there is no usable answer. */
    fun ask(system: String, question: String, maxTokens: Int, timeout: Double = 60.0): Map<*, *>? {
        val text = answer(system, question, maxTokens, timeout, null) ?: return null
        return readJson(text).also { if (it == null) failed++ }
    }

    /** Asks for a text. onProgress hears what of it is there so far. */
    fun write(system: String, question: String, maxTokens: Int, timeout: Double, onProgress: (String) -> Unit): String? = answer(system, question, maxTokens, timeout, onProgress)

    private fun answer(system: String, question: String, maxTokens: Int, timeout: Double, onProgress: ((String) -> Unit)?): String? {
        for (model in models()) {
            if (!hasKey || !admit(model, if (onProgress != null) QUIET_SEC else timeout)) continue
            val text = askModel(model, system, question, maxTokens, timeout, onProgress)
            if (text != null || pauseLeft(model) == 0.0) return text
        }
        return null
    }

    /** Whether another model could answer at once. */
    private fun anotherIsFree(model: String) = models().any { it != model && pauseLeft(it) == 0.0 }

    private fun askModel(model: String, system: String, question: String, maxTokens: Int, timeout: Double, onProgress: ((String) -> Unit)?): String? {
        val thinks = model in THINKING
        val config = buildMap<String, Any?> {
            put("temperature", 0.0)
            put("maxOutputTokens", if (thinks) maxTokens + THINKING_ROOM else maxTokens)
            if (thinks) put("thinkingConfig", mapOf("thinkingLevel" to THINKING[model]))
            if (onProgress == null) put("responseMimeType", "application/json")
        }
        val payload = Json.write(mapOf(
            "systemInstruction" to mapOf("parts" to listOf(mapOf("text" to system))),
            "contents" to listOf(mapOf("role" to "user", "parts" to listOf(mapOf("text" to question)))),
            "generationConfig" to config,
        ))
        requests++
        for (attempt in 0 until TRIES) {
            if (stopped.count == 0L) return null
            val text = try {
                if (onProgress != null) stream(model, payload, timeout, onProgress) else whole(model, payload, timeout)
            } catch (e: IOException) {
                failed++
                if (e is InterruptedIOException && "connect" !in (e.message ?: "")) { // Google was reached but says nothing: this model is overloaded
                    leaveAlone(model, "slow", 0.0)
                    return null
                }
                online = false
                trouble = "connection"
                return null
            } catch (no: Refused) {
                val wait = if (no.delay > 0.0) no.delay else min(8.0, 0.5 * 2.0.pow(attempt)) * Random.nextDouble(0.75, 1.25)
                // Whoever wants to read an article does not wait for long, and nobody does while the other model is free.
                val patience = if (onProgress != null || anotherIsFree(model)) SHORT_DELAY else LONG_DELAY
                if (no.kind == "busy" && wait <= patience && attempt < TRIES - 1) {
                    stopped.await((wait * 1000).toLong(), TimeUnit.MILLISECONDS)
                    continue
                }
                failed++
                if (no.kind in PAUSE && (no.kind != "model" || model != LIGHT_MODEL)) leaveAlone(model, no.kind, no.delay)
                if (no.kind == "key") { online = false; trouble = "connection" } else if (no.kind == "quota") trouble = "quota"
                return null
            }
            if (text.isEmpty()) { failed++; return null }
            synchronized(this) { pauses.remove(model); online = true; trouble = "" }
            return text
        }
        return null
    }

    private fun post(model: String, how: String, payload: String, timeout: Double, quiet: Double = timeout, onLine: ((String) -> Unit)? = null): String = try {
        http.post("$BASE_URL/$model:$how", payload, mapOf("x-goog-api-key" to apiKey), (timeout * 1000).toLong(), (quiet * 1000).toLong(), onLine)
    } catch (e: HttpError) {
        throw refusal(e.status, e.body, e.retryAfter)
    }

    private fun count(answer: Any?) { tokens += answer.at("usageMetadata", "totalTokenCount").number()?.toLong() ?: 0 }

    private fun whole(model: String, payload: String, timeout: Double): String {
        val answer = try { Json.parse(post(model, "generateContent", payload, timeout)) } catch (_: Json.Broken) { null }
        count(answer)
        return textOf(answer)
    }

    /** The answer piece by piece. Each line "data: {...}" holds the next one. */
    private fun stream(model: String, payload: String, timeout: Double, onProgress: (String) -> Unit): String {
        val text = StringBuilder()
        val end = clock() + timeout
        var last: Any? = null
        post(model, "streamGenerateContent?alt=sse", payload, timeout, QUIET_SEC) { line ->
            if (stopped.count == 0L || clock() > end) throw InterruptedIOException("the answer took too long")
            if (!line.startsWith("data:")) return@post
            last = try { Json.parse(line.substring(5)) } catch (_: Json.Broken) { return@post }
            last.at("error")?.let { throw refusal(it.at("code").number()?.toInt() ?: 500, line.substring(5)) }
            text.append(textOf(last))
            onProgress(text.toString())
        }
        count(last)
        return text.toString()
    }

    private companion object {
        const val BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
        // These models think before they answer, by default for long, and thoughts count as output: a short answer would come
        // late or not at all. So they think as little as they accept, with tokens of their own for it.
        val THINKING = mapOf("gemini-4-hydrogen" to "LOW", "gemini-helium" to "LOW")
        const val THINKING_ROOM = 8192
        const val TRIES = 5 // for one question, while Google is only busy
        // How many seconds a model is left alone after a refusal. It doubles with every further one.
        val PAUSE = mapOf("quota" to 900.0, "model" to 900.0, "busy" to 60.0, "slow" to 60.0)
        const val LONGEST_PAUSE = 3600.0
        const val LONG_DELAY = 60.0 // when Google wants a longer wait than this, the question is given up
        const val SHORT_DELAY = 2.5 // the same when somebody waits for the answer, or another model is free
        const val QUIET_SEC = 25.0 // an article for which nothing comes for so long is left to the other model
    }
}
