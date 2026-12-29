package com.tradebot0.nativeapp.intelligence

import com.tradebot0.nativeapp.arena.rounded
import com.tradebot0.nativeapp.data.Http
import com.tradebot0.nativeapp.data.Json
import com.tradebot0.nativeapp.data.at
import com.tradebot0.nativeapp.data.list
import com.tradebot0.nativeapp.data.now
import com.tradebot0.nativeapp.data.number
import com.tradebot0.nativeapp.data.text
import org.w3c.dom.Element
import org.xml.sax.InputSource
import java.io.StringReader
import java.time.OffsetDateTime
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.concurrent.Executors
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.min

/** Not a browser, and says so. SEC EDGAR asks for a contact: that is the project, never a person. */
private const val NEWS_AGENT = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36 TradeBot0-Intelligence/1.0"
private const val EDGAR_AGENT = "TradeBot0 (https://github.com/will095614/TradeBot0/issues)"
private const val MAX_AGE_SEC = 48 * 3600.0 // older stories are left out
private const val MAX_BYTES = 2L shl 20 // of one feed
private const val PER_SOURCE = 5 // stories of one feed at a time
private const val PER_PICK = 2 // and how many of them may be read together
private const val SNIPPET = 450
private const val ENOUGH = 1500 // letters: a feed that sends so much sends the whole text
private const val REMEMBERED = 5000
private const val FORUM_SEC = 900.0 // between two looks at a forum

/** tier says how much a source counts: 1 are wires, prediction markets and security news, 2 trade press and forums, 3 releases of central banks. */
class Feed(val name: String, val tier: Int, val domain: String, val url: String, val kind: String = "rss")

/** Only sources that work without an account, a key or a payment. */
val FEEDS = listOf(
    Feed("Polymarket", 1, "prediction", "https://gamma-api.polymarket.com/events?limit=25&active=true", "polymarket"),
    Feed("SEC EDGAR", 1, "corporate", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&CIK=&type=8-K&company=&dateb=&owner=include&start=0&count=40&output=atom"),
    Feed("Al Jazeera", 1, "geopolitics", "https://www.aljazeera.com/xml/rss/all.xml"),
    Feed("Breaking Defense", 1, "geopolitics", "https://breakingdefense.com/feed/"),
    Feed("The War Zone", 1, "geopolitics", "https://www.twz.com/feed"),
    Feed("gCaptain", 1, "geopolitics", "https://gcaptain.com/feed/"),
    Feed("ForexLive", 1, "macro", "https://www.forexlive.com/feed/news"),
    Feed("FXStreet", 1, "macro", "https://www.fxstreet.com/rss/news"),
    Feed("The Block", 1, "crypto", "https://www.theblock.co/rss.xml"),
    Feed("Tom's Hardware", 2, "tech", "https://www.tomshardware.com/feeds/all"),
    Feed("DigiTimes", 2, "tech", "https://www.digitimes.com/rss/daily.xml"),
    Feed("TechNews", 2, "tech", "https://technews.tw/feed/"),
    Feed("CoinDesk", 2, "crypto", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    Feed("Cointelegraph", 2, "crypto", "https://cointelegraph.com/rss"),
    Feed("Decrypt", 2, "crypto", "https://decrypt.co/feed"),
    Feed("European Central Bank", 2, "macro", "https://www.ecb.europa.eu/rss/press.html"),
    Feed("StockTwits ETH", 2, "forum", "https://api.stocktwits.com/api/2/streams/symbol/ETH.X.json", "stocktwits"),
    Feed("StockTwits BTC", 2, "forum", "https://api.stocktwits.com/api/2/streams/symbol/BTC.X.json", "stocktwits"),
    Feed("St. Louis Fed", 3, "macro", "https://news.research.stlouisfed.org/feed/"),
    Feed("Federal Reserve", 3, "macro", "https://www.federalreserve.gov/feeds/press_all.xml"),
)

// --- What the sources send ------------------------------------------------------------------

private val ENTITIES = mapOf(
    "amp" to "&", "lt" to "<", "gt" to ">", "quot" to "\"", "apos" to "'", "nbsp" to " ", "ndash" to "–", "mdash" to "—", "lsquo" to "‘", "rsquo" to "’",
    "ldquo" to "“", "rdquo" to "”", "hellip" to "…", "bull" to "•", "middot" to "·", "euro" to "€", "pound" to "£", "yen" to "¥", "cent" to "¢", "copy" to "©", "reg" to "®", "trade" to "™",
)
private val ENTITY = Regex("&(#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z]+);")

private fun unescape(text: String): String = ENTITY.replace(text) { found ->
    val name = found.groupValues[1]
    val code = if (name.startsWith("#x", true)) name.drop(2).toInt(16) else if (name.startsWith("#")) name.drop(1).toInt() else -1
    if (code in 1..0x10FFFF) String(Character.toChars(code)) else ENTITIES[name] ?: found.value
}

/** Plain words out of the HTML of a feed. */
fun cleanText(raw: String): String {
    val bare = unescape(raw).replace(Regex("<(script|style)\\b.*?</\\1>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)), " ")
    return unescape(bare.replace(Regex("<[^>]+>"), " ")).replace(Regex("[\\s\\u00a0]+"), " ").trim()
}

/** The date of a feed in seconds, null when there is none. One in the future is a wrong clock: it counts as now. */
fun parseTime(raw: String, now: Double): Double? {
    val text = raw.trim()
    val readers = listOf<(String) -> Double>(
        { OffsetDateTime.parse(it).toEpochSecond().toDouble() },
        { OffsetDateTime.parse(it.replace(' ', 'T') + "Z").toEpochSecond().toDouble() },
        { ZonedDateTime.parse(it.replace(Regex("\\s+"), " ").replace(Regex(" (GMT|UTC|UT|Z)$"), " +0000").replace(" EST", " -0500").replace(" EDT", " -0400"), MAIL).toEpochSecond().toDouble() },
    )
    return readers.firstNotNullOfOrNull { read -> try { read(text) } catch (_: Exception) { null } }?.takeIf { it > 0.0 }?.let { min(it, now) }
}

private val MAIL = DateTimeFormatter.ofPattern("[EEE, ]d MMM yyyy HH:mm[:ss] Z", Locale.US)

/** A page that may be opened: on the web, encrypted, and not some address inside the network at home. */
internal fun safeLink(raw: String): String = raw.trim().takeIf { Regex("https://(?=[^/]*[a-z])[a-z0-9-]+(\\.[a-z0-9-]+)+(/[^\\s\"<>]*)?", RegexOption.IGNORE_CASE).matches(it) && !Regex("https://[^/]*\\.(local|lan|home|internal)(/.*)?", RegexOption.IGNORE_CASE).matches(it) } ?: ""

/** RSS and Atom. */
fun parseFeed(xml: String, feed: Feed, now: Double): List<Story> {
    val factory = DocumentBuilderFactory.newInstance().apply { isNamespaceAware = false; isExpandEntityReferences = false }
    val builder = factory.newDocumentBuilder().apply { setEntityResolver { _, _ -> InputSource(StringReader("")) }; setErrorHandler(null) } // nothing is fetched because a feed names it
    val document = builder.parse(InputSource(StringReader(xml.trimStart('\uFEFF', ' ', '\n', '\r', '\t'))))
    return listOf("item", "entry").flatMap { tag -> document.getElementsByTagName(tag).let { found -> (0 until found.length).map { found.item(it) as Element } } }.mapNotNull { item ->
        val parts = (0 until item.childNodes.length).mapNotNull { item.childNodes.item(it) as? Element }
        /** The text of the first of these children that has one. */
        fun first(vararg names: String) = names.firstNotNullOfOrNull { name -> parts.filter { it.tagName == name }.map { it.textContent.trim() }.firstOrNull { it.isNotEmpty() } } ?: ""
        val title = cleanText(first("title"))
        if (title.isEmpty()) null else Story(
            feed.name, feed.domain, title, parseTime(first("pubDate", "dc:date", "published", "updated", "date"), now) ?: now,
            cleanText(first("description", "summary", "content")).take(SNIPPET), feed.tier,
        ).apply {
            link = safeLink(first("link").ifEmpty { parts.firstOrNull { it.tagName == "link" && it.getAttribute("rel") in setOf("", "alternate") }?.getAttribute("href") ?: "" })
            body = readable(first("content:encoded", "content"))
        }
    }
}

/** What people bet on, with the odds as the snippet: those change all the time, but it stays the same story. */
fun parsePolymarket(raw: String, feed: Feed, now: Double): List<Story> = Json.parse(raw).list().mapNotNull { item ->
    val title = item.at("title").text().trim().ifEmpty { return@mapNotNull null }
    fun inner(name: String) = try { Json.parse(item.at("markets", 0, name).text().ifEmpty { "[]" }).list() } catch (_: Json.Broken) { emptyList() }
    val chances = inner("outcomes").zip(inner("outcomePrices")).joinToString { (name, chance) -> "$name ${rounded((chance.number() ?: 0.0) * 100, 0).toInt()}%" }
    Story(feed.name, feed.domain, title, now, "Odds: $chances. $${"%,.0f".format(Locale.US, item.at("volume24hr").number() ?: 0.0)} traded in 24 hours", feed.tier).apply {
        link = safeLink(item.at("slug").text().let { if (it.isEmpty()) "" else "https://polymarket.com/event/$it" })
        // The odds of each question in it, those with the most money first, and by which rules it is decided.
        body = item.at("markets").list().sortedByDescending { it.at("volume24hr").number() ?: 0.0 }.take(12).joinToString("\n") { m ->
            fun part(name: String) = try { Json.parse(m.at(name).text().ifEmpty { "[]" }).list() } catch (_: Json.Broken) { emptyList() }
            "${m.at("question").text()}: " + part("outcomes").zip(part("outcomePrices")).joinToString { (name, chance) -> "$name ${rounded((chance.number() ?: 0.0) * 100, 0).toInt()}%" } + ", $${"%,.0f".format(Locale.US, m.at("volume24hr").number() ?: 0.0)} in 24 hours"
        } + "\nRules: " + cleanText(item.at("description").text()).take(1500)
    }
}

/** The newest messages of a forum as one story. It is a new one whenever somebody has written. */
fun parseStocktwits(raw: String, feed: Feed, now: Double): List<Story> {
    val messages = Json.parse(raw).at("messages").list().take(20).filter { cleanText(it.at("body").text()).isNotEmpty() }
    if (messages.isEmpty()) return emptyList()
    val lines = messages.joinToString("\n") { m ->
        val mood = m.at("entities", "sentiment", "basic")
        "${m.at("user", "username").text()}${if (mood is String) " [$mood]" else ""}: ${cleanText(m.at("body").text()).take(200)}"
    }
    val written = parseTime(messages[0].at("created_at").text(), now) ?: now
    return listOf(Story(feed.name, feed.domain, "${feed.name}: ${cleanText(messages[0].at("body").text()).take(80)}", written, lines.take(1200), feed.tier).apply {
        body = messages.joinToString("\n") { m -> "${m.at("user", "username").text()}${(m.at("entities", "sentiment", "basic") as? String)?.let { " [$it]" } ?: ""}: ${cleanText(m.at("body").text()).take(500)}" }
    })
}

// --- Collecting -------------------------------------------------------------------------------

/** Fetches all feeds at once and knows which stories have been read already. */
open class NewsCollector(private val http: Http?) {
    private val seen = LinkedHashSet<String>() // keys of the stories that were read, the oldest first
    private var forumsAt = 0.0

    /** The newest stories of one feed. Empty when it does not answer: the others go on without it. */
    private fun fetchOne(feed: Feed, stopped: () -> Boolean): List<Story> {
        if (stopped() || http == null) return emptyList()
        return try {
            val body = http.get(feed.url, mapOf("User-Agent" to if (feed.name == "SEC EDGAR") EDGAR_AGENT else NEWS_AGENT), timeoutMs = 6000, most = MAX_BYTES)
            val now = now()
            val read = when (feed.kind) { "polymarket" -> parsePolymarket(body, feed, now); "stocktwits" -> parseStocktwits(body, feed, now); else -> parseFeed(body, feed, now) }
            read.filter { now - it.ts <= MAX_AGE_SEC }.sortedByDescending { it.ts }.take(PER_SOURCE)
        } catch (_: Exception) { emptyList() }
    }

    /** Every story that was not read yet, the newest first. One that several outlets carry comes once. */
    open fun fetch(stopped: () -> Boolean = { false }): List<Story> {
        val forums = now() - forumsAt >= FORUM_SEC
        if (forums) forumsAt = now()
        val pool = Executors.newFixedThreadPool(6)
        try {
            val asked = FEEDS.filter { forums || it.kind != "stocktwits" }.map { feed -> pool.submit<List<Story>> { fetchOne(feed, stopped) } }
            val fresh = asked.flatMap { it.get() }.sortedBy { it.ts }.filter { it.key.isNotEmpty() && it.key !in seen }.associateBy { it.key }
            return fresh.values.sortedByDescending { it.ts }
        } finally {
            pool.shutdownNow()
        }
    }

    /** All there is to read about a story: what the feed sent in full, or else its page. "" when neither says more than the snippet. Takes a while. */
    open fun material(story: Story): String {
        if (story.body.length >= ENOUGH || story.domain == "forum" || story.domain == "prediction") return story.body
        val page = if (http == null || story.link.isEmpty()) "" else try {
            readable(http.get(story.link, mapOf("User-Agent" to NEWS_AGENT, "Accept" to "text/html"), timeoutMs = 7000, most = MAX_BYTES))
        } catch (_: Exception) { "" }
        return listOf(page, story.body, story.snippet).maxBy { it.length }.also { if (page.length > story.body.length) story.body = page }
    }

    /** Remembers what was read. Everything else is offered again the next time. */
    fun done(stories: List<Story>) {
        seen += stories.map { it.key }
        while (seen.size > REMEMBERED) seen.remove(seen.first())
    }

    companion object {
        /** The newest stories to read together, not more than two of one source while others have some. */
        fun pick(stories: List<Story>, count: Int): List<Story> {
            val used = HashMap<String, Int>()
            val (first, rest) = stories.partition { used.merge(it.source, 1, Int::plus)!! <= PER_PICK }
            return (first + rest).take(count)
        }
    }
}
