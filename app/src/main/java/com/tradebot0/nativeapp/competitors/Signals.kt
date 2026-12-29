package com.tradebot0.nativeapp.competitors

import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sign
import kotlin.math.sqrt

/*
 * Entry and exit rules of the five bots.
 *
 * One source for live trading and for the evolution tests, so what is tested is what trades. Every rule reads closed
 * candles only and can never see the future.
 *
 * Prices here are statistics (doubles). Order prices, sizes and balances are computed from them in decimals by the
 * competitors and the broker.
 */

const val BASE_SEC = 900 // everything is built from closed 15-minute candles

/** One side of a trade: 0.05% fee plus typical slippage of the simulated broker. */
const val SIDE_COST = 0.00063

/** A trade whose costs eat more than this share of its risk is not worth taking. */
const val MAX_COST_R = 0.25

/** Trend filters: below this efficiency the 15-minute chart goes nowhere. */
const val CHOP_WINDOW = 20
const val CHOP_LEVEL = 0.25

/** Opening range: starts with the US cash session, when ETH volume picks up. */
private const val ORB_OPEN_MIN = 13 * 60 + 30
private const val ORB_LAST_ENTRY_MIN = 20 * 60
private const val DAY = 86400.0

/** One candle. t: when it opened, in seconds. */
data class Candle(val t: Double, val o: Double, var h: Double, var l: Double, var c: Double)

/** Closed candles of one length, oldest first. */
class Candles(val sec: Int, val t: DoubleArray, val o: DoubleArray, val h: DoubleArray, val l: DoubleArray, val c: DoubleArray) {
    val size: Int get() = t.size

    fun from(first: Int) = Candles(sec, t.drop(first), o.drop(first), h.drop(first), l.drop(first), c.drop(first))
    private fun DoubleArray.drop(first: Int) = copyOfRange(first, size)

    /** Longer candles. A group with a missing part is left out. */
    fun every(longer: Int): Candles {
        val k = longer / sec
        if (k == 1) return this
        val full = ArrayList<Int>()
        var i = 0
        while (i < size) {
            val slot = floor(t[i] / longer)
            var j = i
            while (j < size && floor(t[j] / longer) == slot) j++
            if (j - i == k) full.add(i)
            i = j
        }
        fun pick(of: (Int) -> Double) = DoubleArray(full.size) { of(full[it]) }
        return Candles(
            longer, pick { floor(t[it] / longer) * longer }, pick { o[it] }, pick { s -> (s until s + k).maxOf { h[it] } },
            pick { s -> (s until s + k).minOf { l[it] } }, pick { c[it + k - 1] },
        )
    }

    companion object {
        fun of(rows: List<Candle>, sec: Int = BASE_SEC): Candles {
            fun pick(of: (Candle) -> Double) = DoubleArray(rows.size) { of(rows[it]) }
            return Candles(sec, pick { it.t }, pick { it.o }, pick { it.h }, pick { it.l }, pick { it.c })
        }
    }
}

/** A trade to open now. side: 1 long, -1 short. Distances are in price. */
data class Setup(val side: Int, val stop: Double, val target: Double? = null, val trail: Double? = null)

/** shownAs: key in the interface, which carries the unit. */
class Gene(val default: Double, val low: Double, val high: Double, val step: Double, val shownAs: String)

internal class Signals(val side: IntArray, val stop: DoubleArray, val target: DoubleArray? = null, val trail: DoubleArray? = null)

/**
 * When a bot enters, and how long it stays.
 *
 * filtered: whether the shared chop and 1-hour filters apply. Not to the reversal bots, which trade against the last
 * move, and not to the momentum bot: it has its own, stricter test for a straight market, and a second filter only made
 * it enter later.
 */
class Rule internal constructor(
    val sec: Int, val filtered: Boolean, internal val signals: (Candles, Candles, Genes) -> Signals, val genes: Map<String, Gene>, val holdSec: Int? = null, val restSec: Int = 0,
)

typealias Genes = Map<String, Double>

// --- Indicators ------------------------------------------------------------------

/** Exponential average, seeded with the first value. */
fun smooth(x: DoubleArray, alpha: Double): DoubleArray {
    var last = if (x.isEmpty()) 0.0 else x[0]
    return DoubleArray(x.size) { last += alpha * (x[it] - last); last }
}

fun ema(x: DoubleArray, n: Double) = smooth(x, 2.0 / (n + 1.0))

fun atr(b: Candles, n: Int = 14): DoubleArray =
    smooth(DoubleArray(b.size) { val before = b.c[max(0, it - 1)]; max(b.h[it], before) - min(b.l[it], before) }, 1.0 / n)

/** find(first, end) over the last n values, NaN until there are n of them. */
private inline fun window(size: Int, n: Int, find: (Int, Int) -> Double) = DoubleArray(size) { if (it >= n - 1) find(it - n + 1, it + 1) else Double.NaN }

private fun highest(x: DoubleArray, n: Int) = window(x.size, n) { from, end -> var v = x[from]; for (i in from until end) v = max(v, x[i]); v }
private fun lowest(x: DoubleArray, n: Int) = window(x.size, n) { from, end -> var v = x[from]; for (i in from until end) v = min(v, x[i]); v }

/** How straight the last n moves were: 1 is a line, 0 goes nowhere. */
fun efficiency(c: DoubleArray, n: Int = 20): DoubleArray {
    val steps = DoubleArray(c.size) { if (it == 0) 0.0 else abs(c[it] - c[it - 1]) }
    val way = window(c.size, n) { from, end -> var sum = 0.0; for (i in from until end) sum += steps[i]; sum }
    return DoubleArray(c.size) { if (it < n) Double.NaN else abs(c[it] - c[it - n]) / max(way[it], 1e-9) }
}

/** Only the first candle of each run of the same signal. */
private fun fresh(side: IntArray) = IntArray(side.size) { if (side[it] != (if (it == 0) 0 else side[it - 1])) side[it] else 0 }

private fun minuteOf(t: Double) = t.mod(DAY) / 60.0
private fun dayOf(t: Double) = floor(t / DAY)

/** Average typical price since 00:00 UTC. */
fun sessionMean(b: Candles): DoubleArray {
    var sum = 0.0
    var count = 0
    return DoubleArray(b.size) {
        if (it > 0 && dayOf(b.t[it]) != dayOf(b.t[it - 1])) { sum = 0.0; count = 0 }
        sum += (b.h[it] + b.l[it] + b.c[it]) / 3.0
        count++
        sum / count
    }
}

/** High and low of the day's opening range, NaN while it is still forming. */
fun openingRange(b: Candles, minutes: Int): Pair<DoubleArray, DoubleArray> {
    val hi = DoubleArray(b.size) { Double.NaN }
    val lo = DoubleArray(b.size) { Double.NaN }
    val need = minutes * 60 / b.sec
    var i = 0
    while (i < b.size) {
        val day = dayOf(b.t[i])
        var j = i
        while (j < b.size && dayOf(b.t[j]) == day) j++
        val inside = (i until j).filter { minuteOf(b.t[it]) >= ORB_OPEN_MIN && minuteOf(b.t[it]) < ORB_OPEN_MIN + minutes }
        if (inside.isNotEmpty() && inside.size == need) {
            val top = inside.maxOf { b.h[it] }
            val foot = inside.minOf { b.l[it] }
            for (k in i until j) if (minuteOf(b.t[k]) >= ORB_OPEN_MIN + minutes) { hi[k] = top; lo[k] = foot }
        }
        i = j
    }
    return hi to lo
}

/** Fees and slippage of a round trip, as a share of the amount at risk. */
fun costInR(price: Double, stopDistance: Double) = if (stopDistance > 0) 2.0 * SIDE_COST * price / stopDistance else Double.POSITIVE_INFINITY

/** How many of the sorted values are at most v, or below v. */
private fun DoubleArray.upTo(v: Double, including: Boolean = true): Int {
    var lo = 0
    var hi = size
    while (lo < hi) { val m = (lo + hi) / 2; if (this[m] < v || including && this[m] == v) lo = m + 1 else hi = m }
    return lo
}

/** For each candle, the last one of `hours` that had closed by then, -1 before the first. */
private fun lastClosed(b: Candles, hours: Candles): IntArray {
    val ends = DoubleArray(hours.size) { hours.t[it] + hours.sec }
    return IntArray(b.size) { ends.upTo(b.t[it] + b.sec) - 1 }
}

/** For each 15-minute candle, whether the shared filters allow a long (1) or a short (-1). */
class TrendFilters(base: Candles, hours: Candles) {
    private val long: BooleanArray
    private val short: BooleanArray

    init {
        val straight = efficiency(base.c, CHOP_WINDOW)
        if (hours.size < 50) {
            long = BooleanArray(base.size) { !(straight[it] < CHOP_LEVEL) }
            short = long
        } else {
            val fast = ema(hours.c, 50.0)
            val slow = ema(hours.c, 200.0)
            val last = lastClosed(base, hours)
            fun allowed(against: (Int) -> Boolean) = BooleanArray(base.size) { !(straight[it] < CHOP_LEVEL) && !(last[it] >= 49 && against(last[it])) }
            long = allowed { hours.c[it] < fast[it] && fast[it] <= slow[it] }
            short = allowed { hours.c[it] > fast[it] && fast[it] >= slow[it] }
        }
    }

    fun allow(side: Int, at: Int) = (if (side > 0) long else short)[at]
}

// --- Rules: (candles, hourly candles, genes) -> side, stop, target, trail ----------

private infix fun DoubleArray.times(by: Double) = DoubleArray(size) { this[it] * by }

/** Close beyond the recent range while the market moves in a straight line. */
private fun momentum(b: Candles, @Suppress("UNUSED_PARAMETER") hours: Candles, g: Genes): Signals {
    val n = g.getValue("lookback").toInt()
    val a = atr(b)
    val top = highest(b.h, n)
    val foot = lowest(b.l, n)
    val straight = efficiency(b.c)
    val least = g.getValue("entry_level")
    val side = IntArray(b.size) {
        if (it == 0 || !(straight[it] > least)) 0 else (if (b.c[it] > top[it - 1]) 1 else 0) - (if (b.c[it] < foot[it - 1]) 1 else 0)
    }
    return Signals(side, a times g.getValue("stop_atr"), trail = a times g.getValue("exit_atr"))
}

/** The fast hourly average crosses the slow one. The stop then follows the slow one. */
private fun trend(b: Candles, @Suppress("UNUSED_PARAMETER") hours: Candles, g: Genes): Signals {
    val slow = g.getValue("lookback")
    val near = ema(b.c, slow / 4.0)
    val far = ema(b.c, slow)
    val side = fresh(IntArray(b.size) { sign(near[it] - far[it]).toInt() })
    for (i in 0 until min(slow.toInt(), side.size)) side[i] = 0
    return Signals(side, atr(b) times g.getValue("stop_atr"))
}

/** Where the trend bot's stop belongs after each closed hour. */
fun trendStop(b: Candles, g: Genes, side: Int): DoubleArray {
    val mean = ema(b.c, g.getValue("lookback"))
    val a = atr(b)
    return DoubleArray(b.size) { mean[it] - side * g.getValue("exit_atr") * a[it] }
}

/** Break out of the opening range, in the direction of the hourly trend. */
private fun opening(b: Candles, hours: Candles, g: Genes): Signals {
    val (hi, lo) = openingRange(b, g.getValue("lookback").toInt())
    val last = lastClosed(b, hours)
    val swing = atr(hours)
    val mean = ema(hours.c, 48.0)
    val a = DoubleArray(b.size) { if (last[it] >= 0) swing[last[it]] else Double.NaN }
    val straight = efficiency(b.c)
    val side = fresh(IntArray(b.size) { (if (b.c[it] > hi[it] + 0.25 * a[it]) 1 else 0) - (if (b.c[it] < lo[it] - 0.25 * a[it]) 1 else 0) })
    val ok = IntArray(b.size) {
        val trend = if (last[it] >= 0) mean[last[it]] else Double.NaN
        if (side[it] * (b.c[it] - trend) > 0 && straight[it] > g.getValue("entry_level") && minuteOf(b.t[it]) < ORB_LAST_ENTRY_MIN) side[it] else 0
    }
    return Signals(ok, a times g.getValue("stop_atr"), a times g.getValue("exit_atr"))
}

/** A signal counts only when the candle already closed in its direction. */
private fun turned(b: Candles, i: Int, side: Int) = if (sign(b.c[i] - b.o[i]).toInt() == side) side else 0

/** Price is stretched far from the session mean and starts back towards it. */
private fun meanFade(b: Candles, @Suppress("UNUSED_PARAMETER") hours: Candles, g: Genes): Signals {
    val mean = sessionMean(b)
    val a = atr(b)
    val far = g.getValue("entry_level")
    val side = IntArray(b.size) {
        val gap = (b.c[it] - mean[it]) / max(a[it], 1e-9)
        if (minuteOf(b.t[it]) >= 60) turned(b, it, (if (gap < -far) 1 else 0) - (if (gap > far) 1 else 0)) else 0
    }
    return Signals(side, a times g.getValue("stop_atr"), DoubleArray(b.size) { g.getValue("exit_atr") * abs(b.c[it] - mean[it]) })
}

/** A move over about two days that is large for this market, and has begun to turn. */
private fun overreach(b: Candles, @Suppress("UNUSED_PARAMETER") hours: Candles, g: Genes): Signals {
    val n = g.getValue("lookback").toInt()
    val steps = DoubleArray(b.size) { if (it == 0) 0.0 else ln(b.c[it]) - ln(b.c[it - 1]) }
    val usual = window(b.size, 168) { from, end ->
        var mean = 0.0
        for (i in from until end) mean += steps[i]
        mean /= end - from
        var sum = 0.0
        for (i in from until end) sum += (steps[i] - mean) * (steps[i] - mean)
        sqrt(sum / (end - from)) * sqrt(n.toDouble())
    }
    val a = atr(b)
    val far = g.getValue("entry_level")
    val side = IntArray(b.size) {
        val z = if (it < n) Double.NaN else (b.c[it] / b.c[it - n] - 1.0) / max(usual[it], 1e-9)
        turned(b, it, (if (z < -far) 1 else 0) - (if (z > far) 1 else 0))
    }
    return Signals(side, a times g.getValue("stop_atr"), a times g.getValue("exit_atr"))
}

private fun rule(sec: Int, filtered: Boolean, find: (Candles, Candles, Genes) -> Signals, vararg genes: Pair<String, Gene>, hold: Int? = null, rest: Int = 0) =
    Rule(sec, filtered, find, linkedMapOf(*genes), hold, rest)

/** Defaults sit in the middle of ranges that all held up in testing, not on the best single value. */
val RULES: Map<String, Rule> = linkedMapOf(
    "comp_agg" to rule(1800, false, ::momentum,
        "lookback" to Gene(30.0, 20.0, 48.0, 2.0, "breakout_candles"),
        "entry_level" to Gene(0.40, 0.30, 0.50, 0.05, "min_efficiency"),
        "stop_atr" to Gene(2.5, 2.0, 3.5, 0.25, "stop_atr"),
        "exit_atr" to Gene(4.0, 3.0, 6.0, 0.5, "trail_atr")),
    "comp_trail" to rule(3600, true, ::trend,
        "lookback" to Gene(48.0, 36.0, 72.0, 4.0, "slow_average_hours"),
        "stop_atr" to Gene(3.0, 2.0, 3.5, 0.25, "stop_atr"),
        "exit_atr" to Gene(1.5, 1.0, 2.5, 0.25, "trail_atr")),
    "comp_orb" to rule(900, true, ::opening,
        "lookback" to Gene(60.0, 30.0, 90.0, 15.0, "range_minutes"),
        "entry_level" to Gene(0.35, 0.25, 0.50, 0.05, "min_efficiency"),
        "stop_atr" to Gene(2.0, 1.5, 3.0, 0.25, "stop_atr"),
        "exit_atr" to Gene(4.0, 3.0, 6.0, 0.5, "target_atr"), hold = 86400, rest = 14400),
    "comp_vwap" to rule(1800, false, ::meanFade,
        "entry_level" to Gene(4.5, 3.5, 6.0, 0.25, "stretch_atr"),
        "stop_atr" to Gene(2.0, 1.5, 3.0, 0.25, "stop_atr"),
        "exit_atr" to Gene(1.0, 0.7, 1.2, 0.1, "target_share"), hold = 43200),
    "comp_cons" to rule(3600, false, ::overreach,
        "lookback" to Gene(48.0, 36.0, 72.0, 4.0, "move_hours"),
        "entry_level" to Gene(1.25, 1.0, 2.0, 0.125, "move_size"),
        "stop_atr" to Gene(3.0, 2.0, 3.5, 0.25, "stop_atr"),
        "exit_atr" to Gene(6.0, 4.0, 8.0, 0.5, "target_atr"), hold = 172800, rest = 14400),
)

/** The bot's genes. Zero or missing means its default; anything out of range is pulled back in. */
fun genesOf(pid: String, own: Genes = emptyMap()): Genes = RULES.getValue(pid).genes.mapValues { (name, gene) ->
    val value = own[name] ?: 0.0
    if (value > 0) min(gene.high, max(gene.low, value)) else gene.default
}

/** Every trade the rule asks for, by the time its candle closed. Filters are not applied here. */
fun setups(pid: String, base: Candles, genes: Genes, lastOnly: Boolean = false): Map<Double, Setup> {
    val rule = RULES.getValue(pid)
    val b = base.every(rule.sec)
    if (b.size < 60) return emptyMap()
    val s = rule.signals(b, base.every(3600), genes)
    val out = LinkedHashMap<Double, Setup>()
    for (i in (if (lastOnly) b.size - 1 else 0) until b.size) {
        val stop = s.stop[i]
        val target = s.target?.get(i)
        if (s.side[i] != 0 && stop > 0 && stop < Double.POSITIVE_INFINITY && (target == null || target > 0 && target < Double.POSITIVE_INFINITY)) {
            out[b.t[i] + b.sec] = Setup(s.side[i], stop, target, s.trail?.get(i))
        }
    }
    return out
}

/** The trade the newest closed candle asks for. null while this bot's own candle is still open. */
fun latestSetup(pid: String, base: Candles, genes: Genes): Setup? =
    if (base.size == 0) null else setups(pid, base, genes, lastOnly = true)[base.t.last() + base.sec]

/** How one trade of a backtest ended: when, and its result in R after costs. */
class Outcome(val at: Double, val r: Double)

/**
 * Replays one bot over 15-minute candles. Entries fill at the next candle's open. When a candle touches both the stop
 * and the target, the stop counts.
 */
fun backtest(pid: String, base: Candles, genes: Genes): List<Outcome> {
    val rule = RULES.getValue(pid)
    val b = base.every(rule.sec)
    val hours = base.every(3600)
    if (b.size < 60) return emptyList()
    val s = rule.signals(b, hours, genes)
    val filters = if (rule.filtered) TrendFilters(base, hours) else null
    val follow = if (pid == "comp_trail") mapOf(1 to trendStop(b, genes, 1), -1 to trendStop(b, genes, -1)) else null
    val rows = ArrayList<Outcome>()
    val n = base.size
    var free = 0
    for (i in 0 until b.size) {
        val d = s.side[i]
        if (d == 0 || filters != null && !filters.allow(d, min(base.t.upTo(b.t[i] + b.sec - base.sec, including = false), n - 1))) continue
        val start = base.t.upTo(b.t[i] + b.sec, including = false)
        val risk = s.stop[i]
        if (start < free || start >= n || !(risk > 0) || risk.isInfinite()) continue
        val entry = base.o[start]
        if (costInR(entry, risk) > MAX_COST_R) continue
        var level = entry - d * risk
        val goal = s.target?.let { entry + d * it[i] }
        var best = entry
        var k = i
        val end = if (rule.holdSec == null) n else min(n, start + rule.holdSec / base.sec)
        var j = start
        var exit = Double.NaN
        while (j < end) {
            if (if (d > 0) base.l[j] <= level else base.h[j] >= level) exit = if (d > 0) min(base.o[j], level) else max(base.o[j], level)
            else if (goal != null && if (d > 0) base.h[j] >= goal else base.l[j] <= goal) exit = goal
            if (!exit.isNaN()) break
            if (s.trail != null) {
                best = if (d > 0) max(best, base.h[j]) else min(best, base.l[j])
                level = if (d > 0) max(level, best - s.trail[i]) else min(level, best + s.trail[i])
            }
            if (follow != null && k + 1 < b.size && base.t[j] + base.sec >= b.t[k + 1] + b.sec) {
                k++
                level = if (d > 0) max(level, follow.getValue(1)[k]) else min(level, follow.getValue(-1)[k])
            }
            j++
        }
        if (exit.isNaN()) { j = end - 1; exit = base.c[j] }
        val gain = d * (exit / entry - 1.0) - 2.0 * SIDE_COST
        rows.add(Outcome(base.t[j], gain * entry / risk))
        free = j + 1 + rule.restSec / base.sec
    }
    return rows
}
