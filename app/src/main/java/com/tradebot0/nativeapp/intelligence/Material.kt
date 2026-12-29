package com.tradebot0.nativeapp.intelligence

import com.tradebot0.nativeapp.competitors.Candle
import com.tradebot0.nativeapp.data.Json
import com.tradebot0.nativeapp.data.text
import java.util.Locale
import kotlin.math.min

/*
 * What an article is written from. A feed sends a sentence or two about a story, and from that nobody can write more than
 * platitudes. So the whole text is read first: from the feed if it sends it, or else from the page of the story.
 */

private const val MOST = 9000 // letters of a page that are handed on
private const val PARAGRAPH = 40 // what is shorter is a button or a caption
private const val SURE = 1200 // so long a text is the article itself

private val ANY = setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)
private val ASIDE = Regex("<(script|style|noscript|svg|figure|aside|nav|footer|header|form|iframe|button)\\b.*?</\\1\\s*>", ANY)
private val ARTICLE = Regex("<article\\b.*?</article\\s*>", ANY)
private val BLOCK = Regex("<(p|h2|h3|li|blockquote)\\b[^>]*>(.*?)</\\1\\s*>", ANY)
private val WHOLE = Regex("\"articleBody\"\\s*:\\s*\"")
private val CHATTER = Regex("cookie|newsletter|premium stories|subscribe|sign up|sign in|log in|all rights reserved|read more|advertis|disclos|follow us|terms of (use|service)|privacy policy|javascript|訂閱|版權所有|延伸閱讀", RegexOption.IGNORE_CASE)

/** The paragraphs of a page, without menus, advertisements and notices. "" when it has none, as with one that is built by a script. */
fun readable(html: String): String {
    // Many pages repeat their text for search engines, as a string of JSON. Its end is looked for by hand: a pattern would run out of memory on a long one.
    val told = WHOLE.find(html)?.let { found ->
        var end = found.range.last + 1
        while (end < html.length && html[end] != '"') end += if (html[end] == '\\') 2 else 1
        try { cleanText(Json.parse(html.substring(found.range.last, min(end + 1, html.length))).text()) } catch (_: Json.Broken) { "" }
    } ?: ""
    val bare = ASIDE.replace(html, " ")
    fun lines(part: String, lists: Boolean): String {
        val found = LinkedHashSet<String>()
        for (block in BLOCK.findAll(part)) {
            val tag = block.groupValues[1].lowercase()
            val line = cleanText(block.groupValues[2])
            if (tag == "li" && !lists || line.length < (if (tag.startsWith("h")) 8 else PARAGRAPH) || line.length < 200 && CHATTER.containsMatchIn(line)) continue
            found += line
        }
        return found.joinToString("\n")
    }
    // Some pages mark only the teasers of other stories as articles. Then all paragraphs of the page are taken, but not its lists: those are menus.
    val article = ARTICLE.findAll(bare).map { lines(it.value, true) }.maxByOrNull { it.length } ?: ""
    val read = if (article.length >= SURE) article else maxOf(article, lines(bare, false), compareBy { it.length })
    return (if (told.length > read.length) told else read).take(MOST)
}

/** Posts of a forum, one per line as parseStocktwits writes them, and what can be counted in them, so that nobody has to guess it. */
class Posts(text: String) {
    private val lines = text.lines().filter { ": " in it }
    private fun marked(mood: String) = lines.count { "[$mood]: " in it }
    private val up = marked("Bullish")
    private val down = marked("Bearish")

    val facts = "${lines.size} posts by ${lines.map { it.substringBefore(' ').trimEnd(':') }.toSet().size} people; marked bullish $up, marked bearish $down, the others unmarked."

    /** Which way they point. Only when enough of them do so clearly, and then weakly: it is talk. */
    val call = if (up >= 4 && up >= 2 * down) "UP WEAK" else if (down >= 4 && down >= 2 * up) "DOWN WEAK" else "NONE"
}

/** How much the price has moved since then, in percent. null when that is too long ago for the chart, or only just now. */
fun moveSince(charts: Map<Int, List<Candle>>, ts: Double, price: Double): Double? {
    if (price <= 0) return null
    for (minutes in listOf(1, 5, 15)) {
        val candles = charts[minutes].orEmpty()
        if (candles.size < 2 || candles.first().t > ts) continue
        if (candles.last().t <= ts) return null
        return (price / candles.last { it.t <= ts }.c - 1) * 100
    }
    return null
}

/** The market in one line, for whoever writes about it. */
fun marketLine(charts: Map<Int, List<Candle>>, price: Double, change: Double, low: Double, high: Double, published: Double, now: Double): String {
    if (price <= 0) return ""
    fun f(pattern: String, vararg v: Any) = pattern.format(Locale.US, *v)
    val since = moveSince(charts, published, price)?.let { f(", %+.2f%% since this story was published", it) } ?: ""
    val hour = moveSince(charts, now - 3600, price)?.let { f(", %+.2f%% in the last hour", it) } ?: ""
    return f("ETH/USD is at %,.2f: %+.2f%% in 24 hours (from %,.2f to %,.2f)", price, change, low, high) + hour + since + "."
}
