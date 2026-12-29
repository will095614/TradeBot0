package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.competitors.Candle
import com.tradebot0.nativeapp.data.CandleBook
import com.tradebot0.nativeapp.data.EXCHANGES
import com.tradebot0.nativeapp.data.Json
import com.tradebot0.nativeapp.data.at
import com.tradebot0.nativeapp.data.cleanCandles
import com.tradebot0.nativeapp.data.list
import com.tradebot0.nativeapp.data.number
import com.tradebot0.nativeapp.data.parseTicker
import com.tradebot0.nativeapp.data.validQuote
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MarketTest {
    @Test
    fun `candles, momentum and gaps are the same as on Windows`() {
        val g = Golden.all.at("candles")
        val book = CandleBook()
        book.loadMinutes(g.at("minutes").list().map { Candle(it.num(0), it.num(1), it.num(2), it.num(3), it.num(4)) })
        val end = g.num("minutes", 1439, 0) + 60
        assertEquals(g.at("loaded"), book.loadQuarters(Golden.market.take(41 * 96), end))
        val gaps = g.at("ticks").list().withIndex().filter { (_, t) -> book.tick(t.num(0), t.num(1), t.num(2), t.num(3), t.num(4)) }.map { it.index }
        assertEquals(g.at("gaps").list().map { it.number()!!.toInt() }, gaps)
        assertTrue(gaps.isNotEmpty())
        near("rsi", g.num("rsi"), book.rsi)
        near("swing", g.num("swing"), book.swing)
        near("straightness", g.num("straight"), book.straightness!!)
        assertEquals(g.num("closed").toInt(), book.closed.size)
        val charts = book.charts()
        for ((minutes, name) in listOf(1 to "candles", 5 to "candles_5m", 15 to "candles_15m")) {
            val last = g.at("last", name).list()
            val rows = charts.getValue(minutes)
            assertEquals(name, last.last().number()!!.toInt(), rows.size)
            assertEquals(name, last.dropLast(1).map { row -> row.list().map { it.number() } }, rows.takeLast(3).map { listOf(it.t, it.o, it.h, it.l, it.c) })
        }
    }

    @Test
    fun `a chart that was handed out never changes`() {
        val book = CandleBook()
        book.loadMinutes(Golden.rows(List(30) { 3000.0 + it }, step = 60))
        val before = book.charts().getValue(1).last()
        val copy = before.copy()
        book.tick(before.t + 5, 3100.0, 3200.0, 2900.0, 3150.0)
        assertEquals(copy, before)
        assertEquals(3200.0, book.charts().getValue(1).last().h, 0.0)
    }

    @Test
    fun `an odd answer of an exchange never becomes a price`() {
        assertNull(validQuote("X", "NaN"))
        assertNull(validQuote("X", null))
        assertNull(validQuote("X", "-3"))
        assertNull(validQuote("X", "1e400"))
        val q = validQuote("X", "3000.129", bid = "3100", ask = "2900", high = "x", low = null, change = "1.239")!!
        assertEquals(listOf("3000.13", "3000.13", "3000.13", "3000.13", "3000.13", "1.24"), listOf(q.price, q.bid, q.ask, q.high24h, q.low24h, q.change24hPct).map { it.toPlainString() })
        assertNull(parseTicker("not json"))
        assertNull(parseTicker("[1]"))
        assertEquals("3553.02", parseTicker("""{"c":"3553.02","b":"3552.6","a":"3553.4","h":"3593","l":"3493","P":"1.2"}""")!!.price.toPlainString())
    }

    @Test
    fun `each exchange is understood`() {
        val answers = mapOf(
            "binance" to """{"lastPrice":"3000.10","bidPrice":"3000.00","askPrice":"3000.20","highPrice":"3100","lowPrice":"2900","priceChangePercent":"-1.5"}""",
            "kraken" to """{"error":[],"result":{"XETHZUSD":{"a":["3000.20","1","1.0"],"b":["3000.00","2","2.0"],"c":["3000.10","0.1"],"h":["3050","3100"],"l":["2950","2900"],"o":"3045.79"}}}""",
            "coinbase.com/products/ETH-USD/ticker" to """{"price":"3000.10","bid":"3000.00","ask":"3000.20"}""",
            "stats" to """{"open":"3045.79","high":"3100","low":"2900"}""",
        )
        for ((name, ask) in EXCHANGES) {
            val q = ask { url -> Json.parse(answers.entries.first { it.key in url }.value) }
            assertNotNull(name, q)
            assertEquals(name, listOf("3000.10", "3000.00", "3000.20", "3100.00", "2900.00", "-1.50"), listOf(q!!.price, q.bid, q.ask, q.high24h, q.low24h, q.change24hPct).map { it.toPlainString() })
        }
    }

    @Test
    fun `impossible candles are left out`() {
        val rows = cleanCandles(listOf(listOf(120.0, "3", "4", "2", "3"), listOf(60.0, "3", "2", "4", "3"), listOf(60.0, "0", "1", "1", "1"), listOf(1.0, "x"), listOf(60.0, "3", "5", "1", "2")))
        assertEquals(listOf(Candle(60.0, 3.0, 5.0, 1.0, 2.0), Candle(120.0, 3.0, 4.0, 2.0, 3.0)), rows)
    }
}
