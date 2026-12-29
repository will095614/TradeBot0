package com.tradebot0.nativeapp.data

import com.tradebot0.nativeapp.arena.EXACT
import com.tradebot0.nativeapp.arena.HUNDRED
import com.tradebot0.nativeapp.arena.ZERO
import com.tradebot0.nativeapp.arena.usable
import com.tradebot0.nativeapp.competitors.Candle
import java.io.IOException
import java.math.BigDecimal
import java.math.RoundingMode

/* Prices of ETH/USD: what a quote is, the exchanges that are asked while the stream is silent, and past candles. The
 * candles come from the same exchanges in the same order, so that history and live prices join without a jump. */

private const val QUOTE_STALE_SEC = 5.0 // an older quote is never traded on
private const val REST_SEC = 15.0 // an exchange that did not answer is left alone this long

fun now(): Double = System.currentTimeMillis() / 1000.0

class LiveQuote(
    val price: BigDecimal, val bid: BigDecimal, val ask: BigDecimal, val high24h: BigDecimal, val low24h: BigDecimal, val change24hPct: BigDecimal,
    val source: String, val timestamp: Double,
) {
    fun isFresh(now: Double) = now - timestamp <= QUOTE_STALE_SEC
}

/** A finite number of an exchange, to the cent. null for anything else. */
private fun money(raw: Any?): BigDecimal? = when (raw) {
    is BigDecimal -> raw
    is Double -> raw.toString().toBigDecimalOrNull()
    is String -> raw.trim().toBigDecimalOrNull()
    else -> null
}?.takeIf { it.precision() - it.scale() < 20 }?.setScale(2, RoundingMode.HALF_EVEN)

/**
 * A quote from the raw answer of an exchange, or null without a usable price. A missing or impossible detail is replaced
 * by the price itself, so nothing odd ever reaches the simulated exchange.
 */
fun validQuote(source: String, price: Any?, bid: Any? = null, ask: Any? = null, high: Any? = null, low: Any? = null, change: Any? = null): LiveQuote? {
    val at = money(price)?.takeIf(::usable) ?: return null
    fun orPrice(raw: Any?) = money(raw)?.takeIf(::usable) ?: at
    val sane = orPrice(bid) <= orPrice(ask)
    return LiveQuote(at, if (sane) orPrice(bid) else at, if (sane) orPrice(ask) else at, orPrice(high), orPrice(low), money(change) ?: ZERO, source, now())
}

private fun change(price: Any?, open: Any?): BigDecimal? {
    val at = money(price)
    val before = money(open)
    return if (at != null && before != null && usable(before)) (at - before).divide(before, EXACT) * HUNDRED else null
}

private typealias Ask = (String) -> Any?

/** The exchanges, in the order they are asked. */
internal val EXCHANGES: Map<String, (Ask) -> LiveQuote?> = linkedMapOf(
    "Binance" to { get ->
        val q = get("https://api.binance.com/api/v3/ticker/24hr?symbol=ETHUSDT")
        validQuote("Binance", q.at("lastPrice"), q.at("bidPrice"), q.at("askPrice"), q.at("highPrice"), q.at("lowPrice"), q.at("priceChangePercent"))
    },
    "Kraken" to { get ->
        // c: last trade, b and a: best bid and ask, h and l: today's and those of the last 24 hours, o: opening price
        val q = (get("https://api.kraken.com/0/public/Ticker?pair=ETHUSD").at("result") as? Map<*, *>)?.values?.firstOrNull()
        val price = q.at("c", 0)
        validQuote("Kraken", price, q.at("b", 0), q.at("a", 0), q.at("h", 1), q.at("l", 1), change(price, q.at("o")))
    },
    "Coinbase" to { get ->
        val q = get("https://api.exchange.coinbase.com/products/ETH-USD/ticker")
        val day = try { get("https://api.exchange.coinbase.com/products/ETH-USD/stats") } catch (_: Exception) { null }
        validQuote("Coinbase", q.at("price"), q.at("bid"), q.at("ask"), day.at("high"), day.at("low"), change(q.at("price"), day.at("open")))
    },
)

/** Asks one exchange after the other until one tells a price. The one that did is asked first the next time. */
class QuoteCascade(private val http: Http) {
    var preferred = "Binance"
        private set
    private val asleep = HashMap<String, Double>() // exchange -> when it may be asked again

    /** The price now, or null when no exchange answers. */
    fun fetch(stopped: () -> Boolean = { false }): LiveQuote? {
        for (name in EXCHANGES.keys.sortedBy { it != preferred }) {
            if (stopped()) return null
            if ((asleep[name] ?: 0.0) > now()) continue
            val quote = try { EXCHANGES.getValue(name)({ url -> Json.parse(http.get(url, timeoutMs = 1500)) }) } catch (_: IOException) { null } catch (_: Json.Broken) { null }
            if (quote != null) { preferred = name; return quote }
            asleep[name] = now() + REST_SEC
        }
        return null
    }
}

// --- Past candles ----------------------------------------------------------------------

private const val FEWEST = 20 // an answer with less is no history

private fun binance(ask: Ask, minutes: Int, want: Int): List<List<Any?>> {
    var rows = emptyList<List<Any?>>()
    var before = ""
    while (rows.size < want) {
        val interval = if (minutes >= 60) "${minutes / 60}h" else "${minutes}m"
        val page = ask("https://api.binance.com/api/v3/klines?symbol=ETHUSDT&interval=$interval&limit=${minOf(1000, want - rows.size)}$before").list()
        val first = page.firstOrNull().at(0).number() ?: break
        rows = page.map { k -> listOf(k.at(0).number()?.div(1000.0)) + k.list().drop(1).take(4) } + rows
        before = "&endTime=${first.toLong() - 1}"
    }
    return rows
}

private fun kraken(ask: Ask, minutes: Int): List<List<Any?>> =
    (ask("https://api.kraken.com/0/public/OHLC?pair=ETHUSD&interval=$minutes").at("result") as? Map<*, *>).orEmpty().filterKeys { it != "last" }.values.flatMap { it.list() }.map { it.list().take(5) }

private fun coinbase(ask: Ask, minutes: Int, want: Int): List<List<Any?>> {
    val rows = ArrayList<List<Any?>>()
    val step = 300L * minutes * 60
    var end = now().toLong()
    repeat(minOf(10, (want + 299) / 300)) {
        val page = ask("https://api.exchange.coinbase.com/products/ETH-USD/candles?granularity=${minutes * 60}&start=${end - step}&end=$end").list()
        if (page.isEmpty()) return rows
        rows.addAll(page.map { r -> listOf(r.at(0), r.at(3), r.at(2), r.at(1), r.at(4)) })
        end -= step
    }
    return rows
}

/** Sorted by time, one candle for each, without impossible values. */
fun cleanCandles(rows: List<List<Any?>>): List<Candle> = rows.mapNotNull { row ->
    val v = row.map { it.number() ?: 0.0 }
    if (v.size < 5 || v.any { it <= 0.0 }) null else Candle(v[0], v[1], v.subList(1, 5).max(), v.subList(1, 5).min(), v[4])
}.associateBy { it.t }.values.sortedBy { it.t }

/** The candles of the past days, oldest first, the running one included. Empty when no exchange answers. */
fun fetchCandles(http: Http, minutes: Int, days: Int): List<Candle> {
    val want = maxOf(FEWEST, days * 1440 / minutes)
    val ask: Ask = { Json.parse(http.get(it, timeoutMs = 6000)) }
    for (source in listOf({ binance(ask, minutes, want) }, { kraken(ask, minutes) }, { coinbase(ask, minutes, want) })) {
        val candles = try { cleanCandles(source()).takeLast(want) } catch (_: IOException) { continue } catch (_: Json.Broken) { continue }
        if (candles.size >= FEWEST) return candles
    }
    return emptyList()
}
