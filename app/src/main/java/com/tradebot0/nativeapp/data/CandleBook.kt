package com.tradebot0.nativeapp.data

import com.tradebot0.nativeapp.competitors.BASE_SEC
import com.tradebot0.nativeapp.competitors.CHOP_WINDOW
import com.tradebot0.nativeapp.competitors.Candle
import com.tradebot0.nativeapp.competitors.Candles
import com.tradebot0.nativeapp.competitors.atr
import com.tradebot0.nativeapp.competitors.efficiency
import com.tradebot0.nativeapp.competitors.smooth
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

private const val MINUTE = 60
const val CHART_CANDLES = 160 // what the widest chart has room for
private const val KEPT_MINUTES = 1500 // a day and a bit, enough for a chart of 5-minute candles
const val SIGNAL_DAYS = 95 // of closed 15-minute candles, for the rules and for evolution
private const val SIGNAL_CANDLES = SIGNAL_DAYS * 86400 / BASE_SEC

/** Adds prices to the candle they belong to, in place. Returns true when they began a new one. What is older than the running candle comes too late and is left out. */
private fun MutableList<Candle>.put(sec: Int, t: Double, o: Double, h: Double, l: Double, c: Double): Boolean {
    val start = floor(t / sec) * sec
    val last = lastOrNull()
    if (last != null && start < last.t) return false
    if (last != null && start == last.t) {
        last.h = max(last.h, h)
        last.l = min(last.l, l)
        last.c = c
        return false
    }
    add(Candle(start, o, h, l, c))
    return true
}

private fun MutableList<Candle>.keep(count: Int) { if (size > count) subList(0, size - count).clear() }

/**
 * The candles of the live market: those of 1, 5 and 15 minutes for the chart, and the closed ones of 15 minutes that the
 * bots decide on. Fed with every price. Knows nothing of the network: loadMinutes and loadQuarters take what was fetched.
 */
class CandleBook {
    var minutes = ArrayList<Candle>()
        private set
    private var fives = ArrayList<Candle>()
    private var quarters = ArrayList<Candle>()
    var closed = ArrayList<Candle>() // of 15 minutes, without gaps
        private set
    var rsi = 50.0
        private set
    var swing = 12.0 // how far a minute usually goes, in dollars (ATR)
        private set
    var straightness: Double? = null // of the closed candles: 1 is a line, 0 goes nowhere
        private set

    /** Takes over the past day. What the live prices made of the last minutes meanwhile goes on top. */
    fun loadMinutes(rows: List<Candle>) {
        val live = minutes
        minutes = ArrayList()
        fives = ArrayList()
        quarters = ArrayList()
        for (r in rows + live) add(r.t, r.o, r.h, r.l, r.c)
        reachBack()
        measure()
    }

    /** Takes over closed 15-minute candles. Returns true when the newest one is among them. */
    fun loadQuarters(rows: List<Candle>, now: Double): Boolean {
        val known = closed.associateByTo(HashMap()) { it.t }
        for (r in rows) if (r.t + BASE_SEC <= now) known[r.t] = r
        closed = ArrayList(known.values.sortedBy { it.t }.takeLast(SIGNAL_CANDLES))
        reachBack()
        judge()
        return closed.isNotEmpty() && closed.last().t + 2 * BASE_SEC > now
    }

    /**
     * Adds the prices of one moment. Returns true when 15 minutes have ended but their candle has holes, after a pause or a
     * lost connection: it has to be fetched, because it would mislead the rules.
     */
    fun tick(ts: Double, o: Double, h: Double, l: Double, c: Double): Boolean {
        if (listOf(ts, o, h, l, c).any { it.isNaN() || it.isInfinite() || it <= 0.0 }) return false
        val before = minutes.lastOrNull()?.t ?: ts
        add(ts, o, h, l, c)
        measure()
        val end = floor(ts / BASE_SEC) * BASE_SEC
        return before < end && !close(end - BASE_SEC)
    }

    private fun add(t: Double, o: Double, h: Double, l: Double, c: Double) {
        if (minutes.isNotEmpty() && floor(t / MINUTE) * MINUTE < minutes.last().t) return
        if (minutes.put(MINUTE, t, o, h, l, c)) minutes.keep(KEPT_MINUTES)
        if (fives.put(5 * MINUTE, t, o, h, l, c)) fives.keep(CHART_CANDLES)
        if (quarters.put(BASE_SEC, t, o, h, l, c)) quarters.keep(CHART_CANDLES)
    }

    /** The minutes cover a day. The chart of 15 minutes shows more, so its older part comes from the closed candles. */
    private fun reachBack() {
        val first = quarters.firstOrNull()?.t ?: Double.POSITIVE_INFINITY
        quarters.addAll(0, closed.takeLast(CHART_CANDLES).filter { it.t < first }.map { it.copy() })
    }

    /** Adds the 15-minute candle that began at start, made of its minutes. False when some are missing. */
    private fun close(start: Double): Boolean {
        val part = minutes.takeLast(2 * BASE_SEC / MINUTE).filter { it.t >= start && it.t < start + BASE_SEC }
        if (closed.isEmpty() || closed.last().t != start - BASE_SEC || part.size * MINUTE != BASE_SEC) return false
        closed.add(Candle(start, part.first().o, part.maxOf { it.h }, part.minOf { it.l }, part.last().c))
        closed.keep(SIGNAL_CANDLES)
        judge()
        return true
    }

    private fun judge() {
        val closes = closed.takeLast(CHOP_WINDOW + 1).map { it.c }.toDoubleArray()
        straightness = if (closes.size > CHOP_WINDOW) efficiency(closes, CHOP_WINDOW).last() else null
    }

    /** Wilder's RSI and ATR of the newest minutes. */
    private fun measure(n: Int = 14) {
        val rows = minutes.takeLast(CHART_CANDLES)
        if (rows.size <= n) return
        val b = Candles.of(rows, MINUTE)
        fun moved(way: Int) = smooth(DoubleArray(b.size - 1) { max(way * (b.c[it + 1] - b.c[it]), 0.0) }, 1.0 / n).last()
        val up = moved(1)
        val down = moved(-1)
        rsi = if (up == 0.0 && down == 0.0) 50.0 else 100.0 * up / (up + down)
        swing = atr(b, n).last()
    }

    /** What the chart shows, by the length of its candles in minutes. Copies, because the running candle goes on. */
    fun charts(): Map<Int, List<Candle>> {
        fun copy(rows: List<Candle>) = rows.takeLast(CHART_CANDLES).let { it.dropLast(1) + it.takeLast(1).map { c -> c.copy() } }
        return mapOf(1 to copy(minutes), 5 to copy(fives), 15 to copy(quarters))
    }
}
