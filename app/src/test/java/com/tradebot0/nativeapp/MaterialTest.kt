package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.competitors.Candle
import com.tradebot0.nativeapp.intelligence.Feed
import com.tradebot0.nativeapp.intelligence.GeminiClient
import com.tradebot0.nativeapp.intelligence.MacroCommander
import com.tradebot0.nativeapp.intelligence.NewsCollector
import com.tradebot0.nativeapp.intelligence.Story
import com.tradebot0.nativeapp.intelligence.marketLine
import com.tradebot0.nativeapp.intelligence.moveSince
import com.tradebot0.nativeapp.intelligence.parseFeed
import com.tradebot0.nativeapp.intelligence.Posts
import com.tradebot0.nativeapp.intelligence.readable
import com.tradebot0.nativeapp.intelligence.safeLink
import com.tradebot0.nativeapp.intelligence.speaks
import com.tradebot0.nativeapp.intelligence.writeArticle
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

/** An article is written from the whole story, not from the two sentences of a feed. */
class MaterialTest {
    private val fact = "The fund took in 1.2 billion dollars on Monday, the most since March, according to the issuer."

    @Test
    fun `the paragraphs of a page are found, and its menus and notices are not`() {
        val menu = "<nav><ul><li>Markets and prices and everything else you never wanted to know</li></ul></nav><script>var a = '<p>$fact</p>'</script>"
        val rest = (1..12).joinToString("") { "<p>Paragraph $it: $fact</p>" }
        val page = "<html>$menu<article><h2>Inflows rise</h2><p>$fact</p>$rest<p>Subscribe to our newsletter for more stories like this one.</p><p>Short</p></article></html>"
        val read = readable(page)
        assertTrue(read, read.startsWith("Inflows rise\n$fact\nParagraph 1: ") && read.endsWith("Paragraph 12: $fact"))
        // Only teasers are marked as articles: the paragraphs around them count.
        val teasers = "<article><p>Another story that has nothing to do with this one at all</p></article>"
        assertTrue(readable("$teasers<div>$rest</div>$teasers").contains("Paragraph 12"))
        // The text for search engines is taken when the page itself has none, however long it is.
        val long = "$fact ".repeat(2000).trim()
        assertEquals(9000, readable("<script type=\"application/ld+json\">{\"articleBody\": \"He said \\\"yes\\\". $long\"}</script>").length)
        assertEquals("", readable("<div id=root></div>"))
        assertEquals("", readable("{\"articleBody\": \"never ends"))
    }

    @Test
    fun `only pages on the web are opened`() {
        for (good in listOf("https://example.com/a-b?c=1&d=2", "https://news.example.co.uk")) assertEquals(good, safeLink(" $good\n"))
        for (bad in listOf("", "http://example.com/a", "https://192.168.0.1/admin", "https://localhost/x", "https://router.local/x", "file:///etc/hosts", "https://a.com@10.0.0.1/", "javascript:alert(1)")) assertEquals(bad, "", safeLink(bad))
    }

    @Test
    fun `the page is read once, and only when the feed did not send the text`() {
        val http = FakeHttp { url, _ -> if ("broken" in url) throw IOException() else "<article>" + (1..20).joinToString("") { "<p>$it $fact</p>" } + "</article>" }
        val c = NewsCollector(http)
        val feed = Feed("S", 1, "crypto", "https://example.com/feed")
        fun item(link: String, more: String) = parseFeed("<rss><channel><item><title>T</title><link>$link</link><description>Two words</description>$more</item></channel></rss>", feed, 0.0).single()
        val short = item("https://example.com/story", "")
        assertTrue(c.material(short).contains("20 $fact"))
        c.material(short)
        assertEquals(1, http.asked.size)
        val whole = item("https://example.com/other", "<content:encoded><![CDATA[" + (1..20).joinToString("") { "<p>$it $fact</p>" } + "]]></content:encoded>")
        assertTrue(c.material(whole).contains("20 $fact"))
        assertEquals("nothing had to be fetched", 1, http.asked.size)
        assertEquals("Two words", c.material(item("https://example.com/broken", "")))
        assertEquals("Two words", c.material(item("http://example.com/plain", "")))
    }

    @Test
    fun `posts are counted`() {
        val some = Posts("ann [Bullish]: \$BTC.X up, \$ETH.X too\nbob [Bearish]: \$btc.x down\nann: nothing to say\nnot a post")
        assertEquals("3 posts by 2 people; marked bullish 1, marked bearish 1, the others unmarked." to "NONE", some.facts to some.call)
        val bears = "a [Bearish]: down\n".repeat(4)
        assertEquals("DOWN WEAK", Posts(bears + "b [Bullish]: up").call)
        assertEquals("NONE", Posts(bears + "b [Bullish]: up\n".repeat(3)).call)
        assertEquals("UP WEAK", Posts("b [Bullish]: up\n".repeat(5)).call)
        // Talk moves nothing much, whatever Gemini says.
        val client = GeminiClient(FakeHttp { _, _ -> "data: ${gemini("> [DOWN STRONG] Most posts are bearish, and one names 1,400 as its target.")}" }, "AIzaSecretSecretSecret")
        assertTrue(writeArticle(client, Story("S", "forum", "Posts", 0.0), "en", bears, "") { _, _ -> }.startsWith("> [DOWN WEAK] Most posts"))
    }

    @Test
    fun `an article in the wrong language is translated, and not shown before`() {
        val english = "> [DOWN WEAK] Money leaves the funds.\n\n- **1.55 billion** dollars left in December.\n- Bitcoin holds 40,800."
        val chinese = "> [DOWN WEAK] 資金流出基金。\n\n- 十二月流出 **15.5 億**美元。\n- 比特幣守住 40,800。"
        assertTrue(speaks(chinese, "zh-Hant") && speaks(english, "en") && !speaks(english, "zh-Hant") && !speaks(chinese, "en"))
        assertFalse("only the first line went wrong", speaks(english.lines()[0] + "\n" + chinese.lines().drop(1).joinToString("\n"), "zh-Hant"))
        assertTrue("nothing to judge yet", speaks("> [DOWN", "zh-Hant"))
        val asked = ArrayList<String>()
        val http = FakeHttp { _, body -> asked += body; "data: ${gemini(if (asked.size == 1) english else chinese)}" }
        val seen = ArrayList<String>()
        val client = GeminiClient(http, "AIzaSecretSecretSecret").apply { online = true }
        assertEquals(chinese, writeArticle(client, Story("S", "crypto", "Funds", 0.0), "zh-Hant", "$fact ".repeat(30), "") { text, _ -> seen += text })
        assertEquals(listOf("", chinese), seen)
        assertTrue(asked[0].contains("Write two to four sections") && asked[0].contains("繁體中文") && asked[1].contains("Translate"))
        // One that cannot be had in the right language is none.
        http.answer = { _, _ -> "data: ${gemini(english)}" }
        assertEquals("", writeArticle(client, Story("S", "crypto", "Funds", 0.0), "zh-Hant", "short", "") { _, _ -> })
    }

    @Test
    fun `Gemini is told how the price moved since the story`() {
        val charts = mapOf(1 to List(60) { Candle(6000.0 + it * 60, 100.0, 100.0, 100.0, 100.0 + it) }, 15 to List(10) { Candle(it * 900.0, 50.0, 50.0, 50.0, 50.0) })
        assertEquals(10.0, moveSince(charts, 6000.0 + 30, 110.0)!!, 1e-9)
        assertEquals("too old for short candles", 120.0, moveSince(charts, 1000.0, 110.0)!!, 1e-9)
        assertEquals(null, moveSince(charts, -5.0, 110.0))
        assertEquals("only just now", null, moveSince(charts, 99999.0, 110.0))
        assertEquals("ETH/USD is at 110.00: +1.50% in 24 hours (from 90.00 to 120.00), +10.00% in the last hour, +10.00% since this story was published.", marketLine(charts, 110.0, 1.5, 90.0, 120.0, 6030.0, 6030.0 + 3600))

        val asked = ArrayList<String>()
        val http = FakeHttp { url, body -> if ("stream" in url) { asked += body; "data: ${gemini("> Nothing for ETH, because it is about silver. " + "Fact. ".repeat(20))}" } else if ("events" in body) gemini("{}") else "{}" }
        val story = Story("S", "crypto", "Ether funds take in money", System.currentTimeMillis() / 1000.0, "Two words").apply { body = "$fact ".repeat(30) }
        val c = MacroCommander(GeminiClient(http, "AIzaSecretSecretSecret").apply { online = true }, object : NewsCollector(null) { override fun fetch(stopped: () -> Boolean) = listOf(story) })
        c.market = { "ETH/USD is at 1,550.00." }
        c.refresh { false }
        assertFalse(c.article(story.id).text.isNullOrEmpty())
        assertTrue(asked.single().contains("MARKET: ETH/USD is at 1,550.00.") && asked.single().contains("MATERIAL") && asked.single().contains("1.2 billion"))
    }
}
