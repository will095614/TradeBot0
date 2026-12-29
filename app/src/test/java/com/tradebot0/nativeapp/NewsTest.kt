package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.arena.OrderSide
import com.tradebot0.nativeapp.data.Http
import com.tradebot0.nativeapp.data.HttpError
import com.tradebot0.nativeapp.data.Json
import com.tradebot0.nativeapp.data.at
import com.tradebot0.nativeapp.data.list
import com.tradebot0.nativeapp.data.number
import com.tradebot0.nativeapp.intelligence.Bias
import com.tradebot0.nativeapp.intelligence.Feed
import com.tradebot0.nativeapp.intelligence.GeminiClient
import com.tradebot0.nativeapp.intelligence.LIGHT_MODEL
import com.tradebot0.nativeapp.intelligence.MacroCommander
import com.tradebot0.nativeapp.intelligence.NewsCollector
import com.tradebot0.nativeapp.intelligence.Story
import com.tradebot0.nativeapp.intelligence.Weight
import com.tradebot0.nativeapp.intelligence.cleanText
import com.tradebot0.nativeapp.intelligence.parseFeed
import com.tradebot0.nativeapp.intelligence.parsePolymarket
import com.tradebot0.nativeapp.intelligence.parseStocktwits
import com.tradebot0.nativeapp.intelligence.parseTime
import com.tradebot0.nativeapp.intelligence.readByRules
import com.tradebot0.nativeapp.intelligence.weigh
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Answers what the test tells it to, and remembers what was asked. */
class FakeHttp(var answer: (String, String) -> String = { _, _ -> "{}" }) : Http {
    val asked = ArrayList<Triple<String, String, Map<String, String>>>()
    override fun get(url: String, headers: Map<String, String>, timeoutMs: Long, most: Long): String { synchronized(asked) { asked += Triple(url, "", headers) }; return answer(url, "") }
    override fun post(url: String, json: String, headers: Map<String, String>, timeoutMs: Long, quietMs: Long, onLine: ((String) -> Unit)?): String {
        synchronized(asked) { asked += Triple(url, json, headers) }
        val text = answer(url, json)
        if (onLine == null) return text
        text.lines().forEach(onLine)
        return ""
    }
}

/** An answer of Gemini with this text. */
fun gemini(text: String) = Json.write(mapOf("candidates" to listOf(mapOf("content" to mapOf("parts" to listOf(mapOf("text" to "hm", "thought" to true), mapOf("text" to text))))), "usageMetadata" to mapOf("totalTokenCount" to 7)))

class NewsTest {
    private val g = Golden.all
    private val now = g.num("news", "now")
    private val feed = Feed("Feed", 2, "crypto", "")
    private class NoNews(val stories: List<Story> = emptyList()) : NewsCollector(null) { override fun fetch(stopped: () -> Boolean) = stories }

    @Test
    fun `stories are read by rules as on Windows`() {
        val wanted = g.at("news", "stories").list()
        val stories = wanted.mapIndexed { i, w -> Story("S$i", "crypto", w.str(0), w.num(1), w.str(2), w.num(3).toInt()).also(::readByRules) }
        wanted.zip(stories).forEach { (w, s) ->
            assertEquals(s.title, w.num(4).toInt(), s.urgency)
            assertEquals(s.title, w.num(5), s.sentiment, 0.0)
            assertEquals(listOf(w.str(6), w.str(7)), listOf(s.key, s.id))
            assertEquals(w.at(8).list(), s.words("zh-Hant").toList())
        }
        g.at("news", "weigh").list().forEachIndexed { k, w -> weigh(stories.take(k), now).let { near("lean", w.num(0), it.lean); near("urgency", w.num(1), it.urgency); near("coverage", w.num(2), it.coverage) } }
    }

    @Test
    fun `feeds are understood`() {
        g.at("clean").list().forEach { assertEquals(it.str(1), cleanText(it.str(0))) }
        g.at("dates").list().dropLast(1).forEach { assertEquals(it.str(0), it.at(1).number()?.let { v -> Math.floor(v) }, parseTime(it.str(0), 1_798_500_000.0)) }
        assertEquals(now, parseTime("2030-01-01T00:00:00Z", now)!!, 0.0)
        fun check(case: Any?, read: (String) -> List<Story>) = read(case.str(0)).let { found ->
            assertEquals(case.at(1).list().map { listOf(it.at(0), it.at(1), it.at(2).number(), it.at(3)) }, found.map { listOf(it.source, it.title, it.ts, it.snippet) })
        }
        g.at("feeds").list().forEach { case -> check(case) { parseFeed(it, feed, now) } }
        check(g.at("polymarket")) { raw -> parsePolymarket(raw, feed, now).map { Story("Polymarket", it.domain, it.title, it.ts, it.snippet) } }
        check(g.at("stocktwits")) { parseStocktwits(it, feed, now) }
    }

    @Test
    fun `a feed cannot make the app fetch anything`() {
        val evil = """<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/hosts">]><rss><channel><item><title>A &x; B</title></item></channel></rss>"""
        val read = try { parseFeed(evil, feed, now).map { it.title } } catch (_: Exception) { emptyList() }
        assertTrue(read.toString(), read.isEmpty() || read == listOf("A B"))
    }

    private fun claim(c: MacroCommander, bias: String, risk: Double, confidence: Double, w: Weight) =
        c.accept(mapOf("directional_bias" to bias, "risk_multiplier" to risk, "confidence" to confidence), w, listOf("a"), System.currentTimeMillis() / 1000.0)

    @Test
    fun `a direction needs news that carry it`() {
        for (w in g.at("supported").list()) {
            val c = MacroCommander(GeminiClient(FakeHttp()), NoNews())
            claim(c, w.str(0), 1.0, w.num(1), Weight(w.num(2), w.num(3), w.num(4)))
            assertEquals(w.toString(), w.str(5), c.direction().bias.name)
        }
    }

    @Test
    fun `news change the size only the way they point`() {
        for (w in g.at("sizing").list()) {
            if (w.str(0) != "BIDIRECTIONAL") continue // the others need news that carry them, see below
            val c = MacroCommander(GeminiClient(FakeHttp()), NoNews())
            claim(c, w.str(0), w.num(1), w.num(2), Weight(w.num(3), 5.0, 3.0))
            near(w.toString(), w.num(4, 0), c.sizing(0.8, OrderSide.BUY))
            near(w.toString(), w.num(4, 1), c.sizing(0.8, OrderSide.SELL))
        }
        val c = MacroCommander(GeminiClient(FakeHttp()), NoNews())
        claim(c, "LONG_ONLY", 1.4, 1.0, Weight(0.4, 7.0, 3.0))
        assertEquals(Bias.LONG_ONLY, c.direction().bias)
        near("long", 1.32, c.sizing(0.8, OrderSide.BUY))
        assertEquals(1.0, c.sizing(0.8, OrderSide.SELL), 0.0)
        assertTrue(c.allows(OrderSide.BUY))
        assertFalse(c.allows(OrderSide.SELL))
        assertEquals(1, c.direction().blockedToday)
        c.checkPrice(3000.0)
        c.checkPrice(2980.0)
        assertEquals(Bias.LONG_ONLY, c.direction().bias)
        c.checkPrice(2969.0) // more than 1% against it
        assertEquals(Bias.BIDIRECTIONAL, c.direction().bias)
        claim(c, "LONG_ONLY", 1.4, 1.0, Weight(0.4, 7.0, 3.0))
        assertEquals("not accepted again so soon", Bias.BIDIRECTIONAL, c.direction().bias)
        assertEquals("and no larger trades because of it", 1.0, c.direction().risk, 0.0)
    }

    @Test
    fun `without a key nothing is sent`() {
        val http = FakeHttp()
        val c = MacroCommander(GeminiClient(http), NoNews(listOf(Story("S", "crypto", "Ether funds rally", now), Story("S", "tech", "台積電上漲", now))))
        c.refresh { false }
        assertEquals(emptyList<Any>(), http.asked)
        assertEquals(listOf("Ether funds rally"), c.shown.map { it.headline })
        assertEquals("AI offline", c.article(c.shown[0].id).reason)
    }

    @Test
    fun `Gemini reads, judges and writes, and its key is only in the header`() {
        val http = FakeHttp { url, body ->
            when {
                body.isEmpty() -> "{}"
                "stream" in url -> "data: ${gemini("第一句。".repeat(60))}\n\ndata: ${gemini("第二句。")}"
                "events" in body -> gemini("""```json {"events":[{"index":1,"urgency_score":99,"sentiment_score":0.8,"headline":"資金流入","summary":"以太幣基金連五天流入"},{"index":7,"headline":"x","summary":"y"}]} ```""")
                else -> gemini("""{"directional_bias":"LONG_ONLY","risk_multiplier":1.2,"confidence":0.9}""")
            }
        }
        val client = GeminiClient(http, " 'AIzaSecretSecretSecret' \n")
        val t = System.currentTimeMillis() / 1000.0
        val c = MacroCommander(client, NoNews(listOf(Story("S", "crypto", "Ether funds take in money", t), Story("S", "crypto", "Second", t - 9000))))
        c.speak("zh-Hant")
        c.refresh { false }
        val shown = c.shown.single()
        assertEquals(listOf<Any>("資金流入", 10, 0.8), listOf(shown.headline, shown.urgency, shown.sentiment))
        assertEquals("one story is not enough for a direction", Bias.BIDIRECTIONAL, c.direction().bias)
        val article = c.article(shown.id)
        assertTrue(article.text!!.endsWith("第二句。"))
        assertFalse("thoughts are left out", "hm" in article.text!!)
        assertTrue(http.asked.none { "AIza" in it.first || "AIza" in it.second })
        assertTrue(http.asked.all { it.third["x-goog-api-key"] == "AIzaSecretSecretSecret" })
        val before = http.asked.size
        c.article(shown.id)
        assertEquals("an article is written once", before, http.asked.size)
    }

    @Test
    fun `stories are there before Gemini has read them`() {
        val t = System.currentTimeMillis() / 1000.0
        val first = Story("S", "crypto", "Ether funds take in money", t)
        lateinit var c: MacroCommander
        var early = emptyList<String>()
        val http = FakeHttp { _, body ->
            if ("events" in body && early.isEmpty()) early = c.shown.map { it.headline }
            if ("events" in body) gemini("""{"events":[{"index":1,"urgency_score":7,"sentiment_score":0.8,"headline":"資金流入","summary":"以太幣基金連五天流入"}]}""") else "{}"
        }
        c = MacroCommander(GeminiClient(http, "AIzaSecretSecretSecret"), NoNews(listOf(first, Story("S", "crypto", "Never read", t - 60))))
        c.speak("zh-Hant")
        c.refresh { false }
        assertEquals(listOf("Ether funds take in money", "Never read"), early)
        assertEquals("the one that was read has its scores, the other is gone", listOf(Triple("資金流入", 7, 0.8)), c.shown.map { Triple(it.headline, it.urgency, it.sentiment) })
    }

    @Test
    fun `a used-up quota is remembered and the light model takes over`() {
        var clock = 0.0
        val http = FakeHttp { url, _ -> if (LIGHT_MODEL in url) gemini("{\"a\": 1}") else throw HttpError(429, """{"error":{"message":"Quota exceeded: requests per day"}}""") }
        val client = GeminiClient(http, "AIzaSecretSecretSecret", clock = { clock })
        assertEquals(1.0, client.ask("s", "q", 10).num("a"), 0.0)
        assertEquals(LIGHT_MODEL, client.modelInUse)
        assertEquals(2, http.asked.size)
        repeat(5) { client.ask("s", "q", 10) }
        assertEquals("the first model is left alone", 7, http.asked.size)
        clock += 901.0
        client.ask("s", "q", 10)
        assertEquals(9, http.asked.size)
        clock += 901.0 // the second pause is twice as long
        client.ask("s", "q", 10)
        assertEquals(10, http.asked.size)
    }

    @Test
    fun `nobody waits for a model that is busy or silent`() {
        for (trouble in listOf(HttpError(429, """{"error":{"message":"Too many requests per minute","details":[{"retryDelay":"37s"}]}}"""), java.net.SocketTimeoutException("timeout"))) {
            val http = FakeHttp { url, _ -> if (LIGHT_MODEL in url) (if ("stream" in url) "data: ${gemini("Written.")}" else gemini("{\"a\": 1}")) else throw trouble }
            val client = GeminiClient(http, "AIzaSecretSecretSecret").apply { online = true }
            val began = System.nanoTime()
            assertEquals("Written.", client.write("s", "q", 10, 60.0) { })
            assertEquals(1.0, client.ask("s", "q", 10).num("a"), 0.0)
            assertTrue("$trouble", (System.nanoTime() - began) / 1e9 < 2)
            assertEquals("the first one is asked once and then left alone", 3, http.asked.size)
            assertTrue("the key still works", client.online)
        }
    }

    @Test
    fun `a key is checked before it counts`() {
        val http = FakeHttp { _, _ -> throw HttpError(400, """{"error":{"message":"API key not valid"}}""") }
        val client = GeminiClient(http)
        assertEquals("This does not look like a key from Google", client.check("abc"))
        assertEquals("This does not look like a key from Google", client.check("金鑰金鑰金鑰金鑰金鑰"))
        assertEquals(0, http.asked.size)
        assertEquals("Google does not accept this key", client.check("AIzaSecretSecretSecret"))
        http.answer = { _, _ -> throw java.net.UnknownHostException() }
        assertEquals("Google cannot be reached. Check your connection", client.check("AIzaSecretSecretSecret"))
        http.answer = { _, _ -> "{}" }
        assertNull(client.check("AIzaSecretSecretSecret"))
    }
}
