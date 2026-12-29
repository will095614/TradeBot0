package com.tradebot0.nativeapp.data

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import kotlin.math.min

private val URLS = listOf("wss://stream.binance.com:9443/ws/ethusdt@ticker", "wss://stream.binance.com:443/ws/ethusdt@ticker")
private const val SILENT_SEC = 3.0 // without a price for this long, the stream counts as silent
private const val LOST_MS = 15_000L // without any message for this long, the connection is opened anew
private const val FIRST_WAIT = 1000L // between two attempts to connect
private const val LONGEST_WAIT = 15_000L

/**
 * A 24 hour ticker of Binance, or null when the message is something else. c: last price, b and a: best bid and ask, h and
 * l: high and low, P: change in percent.
 */
fun parseTicker(message: String): LiveQuote? {
    val t = try { Json.parse(message) } catch (_: Json.Broken) { null } as? Map<*, *> ?: return null
    return validQuote("Binance", t["c"], t["b"], t["a"], t["h"], t["l"], t["P"])
}

/**
 * The stream of live prices. While it is silent, the exchanges in Quotes.kt are asked instead. Listens on a thread of its
 * own, hands every price to onQuote, and connects again by itself.
 */
class PriceStream(client: OkHttpClient?, private val onQuote: (LiveQuote) -> Unit) {
    private val client = client?.newBuilder()?.pingInterval(20, TimeUnit.SECONDS)?.readTimeout(0, TimeUnit.SECONDS)?.build()
    @Volatile private var lastQuoteAt = 0.0
    @Volatile private var run: Run? = null

    fun isFresh(now: Double = now()) = now - lastQuoteAt < SILENT_SEC

    fun start() {
        if (client == null || run != null) return
        run = Run(client).also { r -> r.worker = thread(name = "PriceStream", isDaemon = true) { r.go() } }
    }

    fun stop() {
        run?.let { it.stopped = true; it.worker?.interrupt() }
        run = null
        lastQuoteAt = 0.0
    }

    private inner class Run(val client: OkHttpClient) {
        @Volatile var stopped = false
        var worker: Thread? = null

        fun go() {
            var wait = FIRST_WAIT
            var attempt = 0
            try {
                while (!stopped) {
                    if (listen(URLS[attempt % URLS.size])) wait = FIRST_WAIT else attempt++ // the other address may work
                    Thread.sleep(wait)
                    wait = min(LONGEST_WAIT, wait * 3 / 2)
                }
            } catch (_: InterruptedException) {
            }
        }

        /** Hands on prices until the connection ends. Says whether there was one. */
        private fun listen(url: String): Boolean {
            val messages = LinkedBlockingQueue<String>()
            val socket = client.newWebSocket(Request.Builder().url(url).header("User-Agent", USER_AGENT).build(), object : WebSocketListener() {
                override fun onMessage(webSocket: WebSocket, text: String) { messages.add(text) }
                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { messages.add(END) }
                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { messages.add(END) }
                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { messages.add(END) }
            })
            var heard = false
            try {
                while (!stopped) {
                    val message = messages.poll(LOST_MS, TimeUnit.MILLISECONDS) ?: return heard
                    if (message === END) return heard
                    parseTicker(message)?.let { if (!stopped) { heard = true; lastQuoteAt = it.timestamp; onQuote(it) } }
                }
            } finally {
                socket.cancel()
            }
            return heard
        }
    }

    private companion object {
        val END = String(charArrayOf('e', 'n', 'd'))
    }
}
