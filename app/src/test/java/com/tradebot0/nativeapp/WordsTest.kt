package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.intelligence.FEEDS
import com.tradebot0.nativeapp.intelligence.isChinese
import com.tradebot0.nativeapp.ui.Daylight
import com.tradebot0.nativeapp.ui.Words
import com.tradebot0.nativeapp.ui.heard
import com.tradebot0.nativeapp.ui.languageOf
import com.tradebot0.nativeapp.ui.tr
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.util.Locale
import java.util.TimeZone

/** Every text is there in three languages, and nothing is left over. */
class WordsTest {
    private val text = File("src/main/assets/words.txt").readText()
    private val sources = File("src/main/java").walk().filter { it.extension == "kt" }.map { it.readText() }.toList()
    private val literal = Regex("\"((?:[^\"\\\\\\n]|\\\\.)*)\"")
    private fun plain(s: String) = s.replace("\\\"", "\"").replace("\\$", "$").replace("\\u00a0", "\u00a0").replace("\\\\", "\\")
    private val literals = sources.flatMap { source -> literal.findAll(source).map { plain(it.groupValues[1]) } }.toSet()
    private val parts = text.split("=== heard ===").map { part -> part.lines().filter { it.isNotBlank() }.map { it.split(" | ") } }

    @Before fun load() = Words.load(text)
    @After fun english() = Words.speak("en")

    @Test
    fun `every line has three languages with the same holes`() {
        for (row in parts.flatten()) {
            assertEquals(row.toString(), 3, row.size)
            fun holes(s: String) = Regex("\\{\\d}").findAll(s).map { it.value }.toSet()
            for (translated in row.drop(1)) assertTrue(row.toString(), holes(translated) == holes(row[0]))
        }
        for (part in parts) assertEquals(part.map { it[0] }.groupBy { it }.filter { it.value.size > 1 }.keys, emptySet<String>())
    }

    @Test
    fun `whatever is shown has a line`() {
        val known = parts[0].map { it[0] }.toSet()
        val asked = sources.flatMap { Regex("\\btr\\(\"((?:[^\"\\\\\\n]|\\\\.)*)\"").findAll(it).map { m -> plain(m.groupValues[1]) } }.toSet()
        assertEquals(emptySet<String>(), asked - known)
        val chosen = sources.flatMap { source -> Regex("\\btr\\(if \\(.*?\\) \"([^\"]+)\"(?: else if \\(.*?\\) \"([^\"]+)\")* else \"([^\"]+)\"").findAll(source).flatMap { it.groupValues.drop(1) } }.filter { it.isNotEmpty() }.map(::plain).toSet()
        assertEquals(emptySet<String>(), chosen - known)
    }

    @Test
    fun `no line is left over`() = assertEquals(emptyList<String>(), parts[0].map { it[0] }.filter { it !in literals })

    @Test
    fun `what the engine says is understood`() {
        Words.speak("zh-Hant")
        val said = listOf(
            "Loading price history", "Looks for a breakout every 30 min", "Looks for an overreaction every hour", "Looks for a new trend every hour", "Watches $1,570 to $1,581 every 15 min",
            "Waits for the range from 13:30 UTC", "Waits for a stretch from $1,572", "Skipped a signal: prices move sideways", "Skipped a signal: the hourly trend points the other way",
            "Skipped a signal: the news points the other way", "Skipped a signal: fees would eat too much of it", "Opened long 12.7 ETH at 3,529.56", "Closed short 3 ETH at 1,500.00, -$12.50",
            "Wanted to go short, stopped by the news", "Better settings for Aggressive, ORB Breakout", "No better settings found, all kept", "Prices are paused. Resume them to trade", "There is no live price right now",
            "Close your position first", "There is no open position", "Enter a size above zero", "Leverage goes up to 3x", "The stop has to be below the price now", "The target has to be above your entry",
            "One position can hold 70% of your equity at most", "Not enough cash for this size", "The order was not accepted. Change it and try again", "Google answered with an error (HTTP 500)",
            "Gemini quota reached. Try again in about 12 min", "this story is gone", "The key was removed", "All data and the API key are gone from this phone.", "TradeBot0 could not write there",
            "Android could not encrypt the key, so it was not saved. Try again", "Could not delete: settings. Your saved API key may still be on this phone. Try again",
        )
        for (sentence in said) assertTrue(sentence, isChinese(heard(sentence)))
        assertEquals("積極動能、開盤突破找到更好的設定", heard("Better settings for Aggressive, ORB Breakout"))
        assertEquals("平空 3 ETH，價格 1,500.00，-$12.50", heard("Closed short 3 ETH at 1,500.00, -$12.50"))
        assertEquals("arena.db", heard("arena.db"))
        for (feed in FEEDS) heard(feed.name)
    }

    @Test
    fun `words are filled in`() {
        assertEquals("2 of 6", tr("{0} of {1}#step", 2, 6))
        assertEquals("Close", tr("Close#position"))
        assertEquals("Cash $1,000.00", tr("Cash \${0}", "1,000.00"))
        Words.speak("zh-Hans")
        assertEquals("平仓", tr("Close#position"))
        assertEquals("关闭", tr("Close"))
    }

    @Test
    fun `the first start speaks the language of the phone`() {
        val wanted = mapOf("zh-Hant-TW" to "zh-Hant", "zh-TW" to "zh-Hant", "zh-Hant-HK" to "zh-Hant", "zh-Hans-TW" to "zh-Hans", "zh-Hans-CN" to "zh-Hans", "zh-CN" to "zh-Hans", "en-US" to "en", "ja-JP" to "en")
        for ((phone, language) in wanted) assertEquals(phone, language, languageOf(Locale.forLanguageTag(phone)))
    }

    @Test
    fun `the sun rises where the phone is`() {
        val sky = Daylight(File("src/main/assets/zones.txt").readText())
        val taipei = TimeZone.getTimeZone("Asia/Taipei")
        val noon = 1_798_516_800_000 // 2026-12-29, 12:00 in Taipei
        val today = sky.today(noon, taipei)
        assertEquals(listOf("Taipei", "06:38", "17:14"), listOf(today.city, today.rise, today.set)) // as the almanac says, to the minute
        assertEquals(0f, sky.night(noon, taipei), 0f)
        assertEquals(1f, sky.night(noon + 12 * 3_600_000, taipei), 0f)
        val north = sky.today(noon, TimeZone.getTimeZone("Arctic/Longyearbyen"))
        assertEquals("", north.rise + north.set)
        assertEquals("", sky.today(noon, TimeZone.getTimeZone("UTC")).city)
    }
}
