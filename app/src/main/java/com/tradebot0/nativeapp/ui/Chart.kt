package com.tradebot0.nativeapp.ui

import com.tradebot0.nativeapp.competitors.Candle
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/*
 * The chart on the picture: the sun at the newest price, the last 24 hours as mountains, the candles, and the entry, stop
 * and target of the chosen seat.
 *
 * Chart.show(input) says what should be there. The chart glides to it, and whatever stands on it asks for its place while it
 * is drawn, so it moves in the same steps. While the user joins the bots, the candles are out of the window on the left, and
 * the sun itself comes up in the middle (input.out).
 */

/** Where the candles go. The newest one is at right. times: height of the time labels. slack: how far below a level may be drawn. close: how much larger the candles are.
 * scale: from the newest candle to the middle of the price scale. */
data class Room(val w: Float, val h: Float, val left: Float, val right: Float, val top: Float, val bottom: Float, val times: Float, val slack: Float = 6f, val close: Float = 1f, val scale: Float = 53f)

/** A trade that is open, with a bead on the chart. at: when it was opened. */
data class Mark(val id: String, val at: Double, val price: Double)

/** The levels of one seat. waiting: a limit order that has not been filled. */
data class Levels(val id: String, val color: String, val entry: Double, val stop: Double?, val target: Double?, val at: Double, val waiting: Boolean = false)

/** The levels of the order that is being written. */
data class Edit(val entry: Double, val stop: Double?, val target: Double?)

data class ChartInput(
    val candles: List<Candle>, val minutes: Int, val price: Double, val day: List<Double>, val dark: Float, val averages: Boolean, val offline: Boolean,
    val quiet: Boolean, // no words on it, as behind the news
    val alone: Boolean, val out: Boolean, val sun: Float, val marks: List<Mark>, val seat: Levels?, val edit: Edit?,
    val levels: List<Double>, // prices that have to be in view
)

/** Words on the picture, drawn over the glass. pill: width of the dark pill behind them, 0 for none. y: their middle. */
class Label(val text: String, val x: Float, val y: Float, val color: Ink, val alpha: Float, val bold: Boolean, val pill: Float = 0f)

private const val NOWHERE = 1e6f // height of a curve where there is none
private const val BEAD = 28f
private const val PILL = 23f

fun number(v: Double, places: Int = 2): String = "%,.${places}f".format(Locale.US, v)
fun clockOf(t: Double): String = SimpleDateFormat("HH:mm", Locale.US).format(Date((t * 1000).toLong()))

/** width: how wide some words are, in dp. */
class Chart(private val width: (String, Boolean) -> Float) {
    private val up = rgba("#7CE7C3")
    private val down = rgba("#FFAB8C")
    private val text = rgba("#F4F9FA")
    private val white = rgba("#FFFFFF")

    private var room = Room(0f, 0f, 0f, 0f, 0f, 0f, 0f)
    private var input: ChartInput? = null // what should be shown

    /** Every number of the picture that can glide. */
    private class View {
        var zero = 0.0; var k = 0.0; var price = 0.0; var entry = 0.0; var stop = 0.0; var target = 0.0
        var step = 0f; var slip = 0f; var right = 0f; var light = 0f; var dark = 0f; var averages = 0f; var lit = 0f
        var top = 0f; var bottom = 0f; var times = 0f; var words = 0f; var sun = 0f; var edit = 0f; var line = 0f
        var tags = floatArrayOf(-22f, -22f, -22f); var aside = HashMap<String, Float>()

        fun copy() = View().also { it.put(this, this, 0f) }

        /** Becomes what lies between two views. */
        fun put(a: View, b: View, s: Float) {
            fun f(x: Float, y: Float) = x + (y - x) * s
            fun d(x: Double, y: Double) = x + (y - x) * s
            zero = d(a.zero, b.zero); k = d(a.k, b.k); price = d(a.price, b.price); entry = d(a.entry, b.entry); stop = d(a.stop, b.stop); target = d(a.target, b.target)
            step = f(a.step, b.step); slip = f(a.slip, b.slip); right = f(a.right, b.right); light = f(a.light, b.light); dark = f(a.dark, b.dark); averages = f(a.averages, b.averages); lit = f(a.lit, b.lit)
            top = f(a.top, b.top); bottom = f(a.bottom, b.bottom); times = f(a.times, b.times); words = f(a.words, b.words); sun = f(a.sun, b.sun); edit = f(a.edit, b.edit); line = f(a.line, b.line)
            tags = FloatArray(3) { f(a.tags[it], b.tags[it]) }
            aside = b.aside.mapValuesTo(HashMap()) { (id, v) -> f(a.aside[id] ?: v, v) }
        }
    }

    private var now: View? = null // what is on the picture: numbers on their way to the input
    private var line: Levels? = null
    private var oldLine: Pair<Levels, FloatArray>? = null // levels of the chosen seat that fade out, and where their tags were
    private var goal: Any? = null
    private var lineKey = ""
    private var newest = 0.0
    private var minutes = 1
    private var held: Pair<Double, Double>? = null
    private var ridgesKey: Any? = null
    private var table = FloatArray(0)

    private class Pace(val ms: Int, val shape: (Float) -> Float, val until: Long)
    private class Way(var from: View, var to: View, var share: Float, val ends: Long)
    private var pace: Pace? = null
    private var way: Way? = null
    private var halt: () -> Unit = {}

    private class Push(val at: Long, val strong: Float)
    private var pushes = emptyList<Push>()
    private var swimmer = 0f to 0f // where someone swims along the candles, and how far they give way

    // --- Where things belong ------------------------------------------------------------------------

    private fun step() = max(6.6f, min(15f, room.right / 124)) * room.close
    private fun count(right: Float, wide: Float) = ceil(right / wide).toInt() + 1 // so many candles have room
    private fun last() = input!!.candles.last()
    private fun span() = 60.0 * input!!.minutes
    private fun barStart(t: Double) = floor(t / span()) * span()

    val ready: Boolean get() = input.let { it != null && it.price > 0 && it.candles.size > 1 } && room.w > 0 && now != null

    /** Labels stay between the top and the bottom of the chart. */
    private fun clampY(y: Float, top: Float, bottom: Float) = max(top - 12f, min(bottom + room.slack, y))
    private fun clampY(y: Float) = now!!.let { clampY(y, it.top, it.bottom) }

    private class Geometry(val bars: List<Candle>, val lo: Double, val hi: Double, val k: Double, val bottom: Float) {
        fun y(price: Double) = (bottom - (price - lo) * k).toFloat()
        fun price(y: Float) = lo + (bottom - y) / k
    }

    /** Price to height. */
    private fun geometry(): Geometry {
        val i = input!!
        val bars = i.candles.takeLast(count(room.right, step()))
        val all = i.levels.filter { it > 0 } + i.price
        var lo = min(bars.minOf { it.l }, all.min())
        var hi = max(bars.maxOf { it.h }, all.max())
        if (hi - lo < i.price * 0.0004) { val middle = (hi + lo) / 2; lo = middle - i.price * 0.0002; hi = middle + i.price * 0.0002 }
        held?.let { lo = it.first; hi = it.second }
        return Geometry(bars, lo, hi, (room.bottom - room.top) / (hi - lo), room.bottom)
    }

    /** The same on the picture of the moment. */
    private fun y(price: Double) = now!!.let { (it.zero - it.k * price).toFloat() }
    private fun back(t: Double) = max(0.0, (barStart(last().t) - barStart(t)) / span()).toFloat() // so many candles ago
    private fun x(t: Double) = now!!.let { it.right - min(room.right - room.left, max(0f, back(t) - it.slip) * it.step) }

    /**
     * Whoever comes into the market pushes the newest candle, and the push runs on from candle to candle, like the wave of a
     * crowd: how far the candle n places back is lifted at this moment.
     */
    private fun lift(n: Float): Float {
        val v = now!!
        var sum = if (swimmer.second == 0f) 0f else swimmer.second * exp(-((v.right - (n - v.slip) * v.step - swimmer.first) / 60).pow(2))
        val time = Motion.shown()
        for (p in pushes) {
            val age = ((time - p.at) / 1000).toFloat() - n * 0.011f
            if (age > 0) sum += p.strong * 1.8f * exp(-n / 70 - age * 3.4f) * sin(age * 8)
        }
        return sum
    }

    /**
     * Heights at which no label covers another: gap apart, as near as can be to where each belongs. The first keeps its place
     * if it can, and the others make way for it. null: this one is not shown.
     */
    private fun apart(wanted: List<Float?>, gap: Float, top: Float, bottom: Float, times: Float): List<Float?> {
        val ys = wanted.toMutableList()
        val order = ys.indices.filter { ys[it] != null }.sortedBy { ys[it] }
        val first = order.indexOf(0)
        val low = min(bottom + room.slack, times - 24f)
        fun at(i: Int) = ys[order[i]]!!
        for (i in first - 1 downTo 0) ys[order[i]] = min(at(i), at(i + 1) - gap)
        if (first >= 0) for (i in first + 1 until order.size) ys[order[i]] = max(at(i), at(i - 1) + gap)
        for (i in order.indices.reversed()) ys[order[i]] = min(at(i), if (i < order.size - 1) at(i + 1) - gap else low)
        for (i in order.indices) ys[order[i]] = max(at(i), if (i > 0) at(i - 1) + gap else top - 12f)
        return ys
    }

    private class Tag(val y: Float, val text: String)

    /** The levels of the chosen seat and what is written next to each. */
    private fun tagsOf(seat: Levels, top: Float, bottom: Float, at: (Double) -> Float): List<Tag?> =
        listOf((if (seat.waiting) "Limit" else "Entry") to seat.entry, "Stop" to seat.stop, "Target" to seat.target).map { (name, v) ->
            if (v == null) return@map null
            val own = at(v)
            val y = clampY(own, top, bottom)
            val words = "${tr(name)} ${number(v)}"
            Tag(y, if (own > y + 1) tr("{0}, below view", words) else if (own < y - 1) tr("{0}, above view", words) else words)
        }

    /**
     * Beads of trades that would cover each other stand side by side: the newest keeps its place, older ones are moved aside.
     * The tags of the chosen seat end before any bead in their way.
     */
    private fun sideBySide(g: Geometry, to: View) {
        class Bead(val id: String, val x: Float, val y: Float)
        val i = input!!
        fun at(t: Double) = max(room.left, room.right - back(t) * step())
        val beads = ArrayList<Bead>()
        for (mark in i.marks.sortedByDescending { it.at }) {
            val own = at(mark.at)
            val y = clampY(g.y(mark.price), room.top, room.bottom)
            fun beside(way: Int) = beads.sortedBy { way * it.x }.fold(own) { x, other ->
                val gap = sqrt(max(0f, (BEAD + 2).pow(2) - (y - other.y).pow(2)))
                if (abs(x - other.x) < gap) other.x + way * gap else x
            }
            val left = beside(-1)
            val x = if (left < room.left) beside(1) else left
            beads += Bead(mark.id, x, y)
            to.aside[mark.id] = x - own
        }
        val seat = i.seat ?: return
        val tags = tagsOf(seat, room.top, room.bottom, g::y)
        val ys = apart(tags.map { it?.y }, PILL + 2, room.top, room.bottom, room.times)
        val own = at(seat.at)
        val start = own + (to.aside[seat.id] ?: 0f)
        tags.forEachIndexed { n, tag ->
            if (tag != null) to.tags[n] = beads.sortedByDescending { it.x }.fold(start - 21f) { end, bead ->
                if (bead.id != seat.id && abs(bead.y - ys[n]!!) < 27 && bead.x - 16 < end && bead.x + 16 > end - width(tag.text, true) - 18) bead.x - 21f else end
            } - own
        }
    }

    // --- Gliding there --------------------------------------------------------------------------------

    fun show(next: ChartInput, snap: Boolean = false) {
        input = next
        if (next.price <= 0 || next.candles.size < 2 || room.w <= 0) return Motion.refresh()
        val g = geometry()
        val edit = next.edit
        val before = now
        val base = edit?.entry ?: if (before != null && before.edit > 0.01f) before.entry else next.price
        val start = barStart(last().t)
        val to = View().apply {
            zero = room.bottom + g.lo * g.k; k = g.k; step = step(); price = next.price; right = room.right; light = room.right + 14f; dark = next.dark
            averages = if (next.averages) 1f else 0f; lit = if (next.offline) 0f else 1f; top = room.top; bottom = room.bottom; times = room.times
            words = if (next.quiet || next.out) 0f else 1f; this.edit = if (edit != null) 1f else 0f
            entry = base; stop = edit?.stop ?: base; target = edit?.target ?: base; line = 1f
            sideBySide(g, this)
            if (next.out) { right = -40f; light = room.w / 2; zero = room.h * 0.5 + next.price * g.k; sun = next.sun; this.edit = 0f }
        }
        val levels = if (edit != null || next.out) null else next.seat
        val key = if (edit != null) "edit" else levels?.let { it.id + it.at } ?: ""
        val wanted = listOf(to.zero, to.k, to.step, to.price, to.right, to.light, to.dark, to.averages, to.lit, to.top, to.bottom, to.times, to.words, to.sun, to.edit, to.entry, to.stop, to.target, to.tags.toList(), to.aside, key, start, levels)
        if (wanted == goal && !snap) return
        goal = wanted
        if (before == null || snap || Motion.calm) {
            halt()
            way = null
            now = to
            line = levels
            oldLine = null
            Motion.refresh()
        } else {
            if (next.minutes != minutes) before.step *= next.minutes.toFloat() / minutes
            else if (start > newest && newest > 0) before.slip += min(8.0, (start - newest) / span()).toFloat() // a new candle pushes the others aside
            if (edit != null && before.edit < 0.01f) { before.entry = base; before.stop = base; before.target = base }
            if (key != lineKey) {
                oldLine = line?.let { it to before.tags.copyOf() }
                before.line = 0f
                before.tags = to.tags.copyOf()
            }
            line = levels
            if (held != null) { before.entry = base; before.stop = to.stop; before.target = to.target } // follows the finger at once
            glideTo(before, to)
        }
        pace = null
        minutes = next.minutes
        newest = start
        lineKey = key
    }

    /**
     * A change of the scene takes its own time (see take). A price that comes in meanwhile bends its way, and does not hurry it.
     */
    private fun glideTo(view: View, to: View) {
        val time = Motion.now()
        val own = pace?.takeIf { it.until > time }
        way?.let { w ->
            if (own == null && w.ends - time > MOVE_MS && w.share < 0.98f) {
                w.from = View().apply { put(to, view, 1 / (1 - w.share)) } // from there, the rest of the way ends at the new goal
                w.to = to
                return
            }
        }
        halt()
        val ms = own?.ms ?: MOVE_MS
        val w = Way(view.copy(), to, 0f, time + ms)
        way = w
        halt = Motion.tween(ms, 0, own?.shape ?: curve) { share ->
            w.share = share
            now?.put(w.from, w.to, share)
            if (share == 1f && way === w) way = null
        }
    }

    /** A new size of the screen applies at once; when only the room for the candles changes, they glide over. */
    fun resize(next: Room) {
        if (next == room) return
        val snap = next.w != room.w || next.h != room.h
        room = next
        input?.let { show(it, snap) }
    }

    // --- Drawing ----------------------------------------------------------------------------------------

    /** Fills one row of the table with the heights of a line through these points, from left to right. */
    private inline fun trace(row: Int, columns: Int, xs: FloatArray, ys: FloatArray, outside: Float?, shape: (Float) -> Float = { it }) {
        var i = 0
        for (column in 0 until columns) {
            val x = (column + 0.5f) * room.w / columns
            while (i < xs.size - 2 && xs[i + 1] < x) i++
            val share = (x - xs[i]) / (xs[i + 1] - xs[i])
            table[row * columns + column] = if (outside != null && (share < 0 || share > 1)) outside else ys[i] + (ys[i + 1] - ys[i]) * (if (share <= 0) 0f else if (share >= 1) 1f else shape(share))
        }
    }

    /** A ridge runs level through every quarter of an hour, with round slopes between. */
    private fun slope(share: Float): Float {
        var lo = 0f
        var hi = 1f
        var t = share
        repeat(10) { t = (lo + hi) / 2; if (1.5f * t - 1.5f * t * t + t * t * t < share) lo = t else hi = t }
        return t * t * (3 - 2 * t)
    }

    /** Two ridges, near and far, from the same 24 hours. Laid out again when a quarter of an hour has passed. */
    private fun ridges(columns: Int): Boolean {
        val day = input?.day ?: emptyList()
        val key = listOf(day.size, day.lastOrNull(), room, columns)
        val lo = day.minOrNull() ?: 0.0
        val hi = day.maxOrNull() ?: 0.0
        val there = day.size >= 8 && hi > lo
        if (key != ridgesKey) listOf(Triple(1, 0.40f, 0.17f), Triple(3, 0.47f, 0.13f)).forEachIndexed { row, (reach, foot, tall) ->
            if (!there) { table.fill(NOWHERE, row * columns, (row + 1) * columns); return@forEachIndexed }
            val heights = FloatArray(day.size) { i ->
                val mean = day.subList(max(0, i - reach), min(day.size, i + reach + 1)).average()
                ((foot - (mean - lo) / (hi - lo) * tall) * room.h).toFloat()
            }
            trace(row, columns, FloatArray(day.size) { it.toFloat() / (day.size - 1) * room.w }, heights, null, ::slope)
        }
        ridgesKey = key
        return there
    }

    /** Draws the chart and returns the words on it. */
    fun paint(pen: Pen): List<Label> {
        val d = now
        val i = input
        val dark = d?.dark ?: i?.dark ?: 0f
        fun colors(vararg pairs: Pair<String, String>) = pairs.flatMap { (day, night) -> blend(day, night, dark).toList() }.toFloatArray()
        val columns = pen.columns
        if (table.size != columns * 5) { table = FloatArray(columns * 5) { NOWHERE }; ridgesKey = null }
        val mountains = ridges(columns)
        val backdrop = mapOf(
            "wash" to colors("#2A4153" to "#1A2A3C", "#46667A" to "#2C4056", "#6E8F9C" to "#33485E", "#5B7E8C" to "#22384A"),
            "water" to colors("#82C8CBA8" to "#608CBE99", "#226E7CE6" to "#244A76E6", "#185B6B" to "#12304E", "#185B6B" to "#12304E"),
            "glow" to colors("#D68652" to "#607CB0", "#703E2C" to "#2C3E64", "#000000" to "#000000", "#000000" to "#000000"),
            "beams" to colors("#FFF6E2" to "#F7FAFF", "#FFBE7E" to "#B4C8EE", "#D9764A" to "#5C7FC4", "#000000" to "#000000"),
        )
        fun f(vararg v: Float) = v
        if (!ready || d == null || i == null) {
            table.fill(NOWHERE, columns * 2)
            pen.table(table)
            pen.back("arena", backdrop + mapOf("sun" to f(0f, 0f, 1f, 0f), "grid" to f(0f, NOWHERE, NOWHERE, 0f), "lamp" to f(1f, 0f, 0f), "averages" to f(0f), "scale" to f(0f), "trail" to f(0f, 0f, 0f)))
            return emptyList()
        }

        val right = d.right
        val bars = i.candles.takeLast(count(max(right, room.right), min(d.step, step()))).toMutableList()
        val far = bars.size - 1
        val lifts = FloatArray(bars.size) { lift((far - it).toFloat()) }
        val sunY = y(d.price) - lifts[far]
        val xs = FloatArray(bars.size) { right - (far - it - d.slip) * d.step }
        bars[far] = bars[far].copy(c = d.price, h = max(bars[far].h, d.price), l = min(bars[far].l, d.price))
        trace(2, columns, xs, FloatArray(bars.size) { y(bars[it].c) - lifts[it] }, null)
        for ((row, n) in listOf(3 to 21, 4 to 9)) {
            var mean = bars[0].c
            if (d.averages > 0.01f) trace(row, columns, xs, FloatArray(bars.size) { mean += (bars[it].c - mean) * 2 / (n + 1); y(mean) - lifts[it] }, NOWHERE)
        }
        pen.table(table)

        val lo = (d.zero - d.bottom) / d.k
        val hi = (d.zero - d.top) / d.k
        val raw = (hi - lo) / max(2, ((d.bottom - d.top) / 62).roundToInt())
        val unit = 10.0.pow(floor(log10(raw)))
        val grid = listOf(1, 2, 5, 10).map { it * unit }.first { it >= raw }
        val first = ceil(lo / grid) * grid
        val time = if (d.sun > 0.01f) pen.time else 0f
        pen.sun(d.light, sunY, blend("#FFD9A6", "#CFDDFB", dark))
        pen.back("arena", backdrop + mapOf(
            "trail" to f(d.sun, d.sun, time), "sun" to f(d.light, sunY, max(260f, room.w * 0.62f), d.lit), "grid" to f(y(first), (grid * d.k).toFloat(), right, d.top),
            "averages" to f(d.averages), "scale" to f(if (i.quiet && !i.alone) 1f else d.words), "lamp" to f(max(30f, room.h * 0.045f), d.sun, time),
        ))

        bars.forEachIndexed { n, b ->
            val own = if (b.c >= b.o) up else down
            val felt = min(0.6f, abs(lifts[n]) / 50)
            val color = if (felt > 0.01f) blend(own, white, felt) else own
            val tall = max(1.6f, abs(y(b.o) - y(b.c)))
            pen.box(xs[n] - 0.6f, y(b.h) - lifts[n], 1.2f, max(1f, y(b.l) - y(b.h)), color)
            pen.box(xs[n] - d.step * 0.33f, y(max(b.o, b.c)) - lifts[n], d.step * 0.66f, tall, color, 1f, min(2f, tall / 2))
        }
        if (pushes.isNotEmpty()) { pushes = pushes.filter { Motion.now() - it.at < 2600 }; if (pushes.isNotEmpty()) Motion.flow() }
        if (d.words < 0.01f) return emptyList() // behind the news, the picture needs no numbers

        val labels = ArrayList<Label>()
        if (d.edit > 0.01f) {
            val x0 = right - editWidth(right)
            val w = right + 14 - x0
            val e = clampY(y(d.entry))
            for ((v, color) in listOf(d.stop to down, d.target to up, d.entry to white)) {
                val y = clampY(y(v))
                if (abs(y - e) > 1) pen.box(x0, min(y, e), w, abs(y - e), color, d.edit * 0.2f)
                if (v == d.entry || abs(y - e) > 1) pen.box(x0, y - 0.9f, w, 1.8f, color, d.edit)
            }
        }
        fun pill(text: String, x: Float, y: Float, color: Ink, alpha: Float, bold: Boolean, w: Float = width(text, bold) + 18) { labels += Label(text, x, y, color, alpha, bold, w) }
        /* A price on the scale fades away where the newest price comes */
        var v = first
        while (v <= hi) {
            val name = number(v, if (grid < 1) 1 else 0)
            val shown = min(1f, (abs(y(v) - sunY) - 28) / 9)
            if (shown > 0) pill(name, right + room.scale - (width(name, false) + 18) / 2, y(v), text, d.words * shown, false)
            v += grid
        }
        /* What the mountains are, written where no candle is in the way */
        val shownLine = line
        val name = tr("Last 24 hours")
        val wide = width(name, false)
        fun free(x: Float, y: Float) = bars.indices.none { xs[it] > x - 12 && xs[it] < x + wide + 8 && y(bars[it].h) < y + 14 && y(bars[it].l) > y - 14 } &&
            !(shownLine != null && x + wide + 8 > x(shownLine.at) && listOf(shownLine.entry, shownLine.stop, shownLine.target).any { it != null && abs(clampY(y(it)) - y) < 18 })
        if (mountains && d.edit < 0.01f) listOf(0.06f to 0.335f, 0.4f to 0.335f, 0.06f to 0.375f, 0.4f to 0.375f).map { (across, down) -> room.left + (right - room.left) * across to room.h * down }
            .firstOrNull { (x, y) -> y > room.top - 6 && free(x, y) }?.let { (x, y) -> labels += Label(name, x, y, text, 0.8f * d.words, false) }
        val every = TIME_GRID.getValue(i.minutes)
        val zone = TimeZone.getDefault().getOffset((bars[far].t * 1000).toLong()) / 1000.0
        bars.forEachIndexed { n, b ->
            if ((b.t + zone).mod(every) < span() && xs[n] > room.left + 20 && xs[n] < right - 6) labels += Label(clockOf(b.t), xs[n] - width("00:00", false) / 2, d.times, text, d.words * min(1f, (xs[n] - room.left - 20) / 30), false)
        }
        /* Entry, stop and target of the chosen seat, drawn out from its bead */
        for ((seat, tags, alpha, grown) in listOfNotNull(oldLine?.let { Drawn(it.first, it.second, 1 - d.line, 1f) }, shownLine?.let { Drawn(it, d.tags, min(1f, d.line * 1.4f), d.line) })) {
            if (alpha < 0.01f) continue
            val own = x(seat.at)
            val from = own + (d.aside[seat.id] ?: 0f)
            val levels = tagsOf(seat, d.top, d.bottom, ::y)
            val ys = apart(levels.map { it?.y }, PILL + 2, d.top, d.bottom, d.times)
            levels.forEachIndexed { n, tag ->
                if (tag == null) return@forEachIndexed
                val color = listOf(rgba(seat.color), down, up)[n]
                if (n > 0 || seat.waiting) pen.dashes(from, tag.y - 0.8f, (right + 14 - from) * grown, 1.6f, color, alpha * d.words) else pen.box(from, tag.y - 0.8f, (right + 14 - from) * grown, 1.6f, color, alpha * d.words)
                val w = width(tag.text, true) + 18
                pill(tag.text, max(room.left - 6, own + tags[n] - w), ys[n]!!, color, alpha * d.words, true, w)
            }
        }
        return labels
    }

    private data class Drawn(val seat: Levels, val tags: FloatArray, val alpha: Float, val grown: Float)

    // --- Places on the picture of the moment, for what stands on it ---------------------------------------------

    /** The bead of a trade. */
    fun place(mark: Mark): Pair<Float, Float> = x(mark.at) + (now!!.aside[mark.id] ?: 0f) to clampY(y(mark.price) - lift(back(mark.at)))

    /** The newest price. */
    val scale: Float get() = room.scale
    val price: Pair<Float, Float> get() = now!!.let { it.right to clampY(y(it.price) - lift(0f)) }
    fun level(price: Double) = clampY(y(price))

    /** Heights for the tags of the order, the entry first. */
    fun handles(levels: List<Double?>, gap: Float): List<Float?> = now!!.let { v -> apart(levels.map { if (it == null) null else clampY(y(it)) }, gap, v.top, v.bottom, v.times) }
    fun editWidth(right: Float = price.first) = min(200f, right * 0.36f)
    fun priceAt(y: Float) = geometry().price(y)

    /** The candle at this place, and where it stands. */
    fun barAt(x: Float): Pair<Candle, Float>? {
        if (!ready) return null
        val bars = geometry().bars
        val n = (bars.size - 1 - (room.right - x) / step()).roundToInt()
        return bars.getOrNull(n)?.let { it to room.right - (bars.size - 1 - n) * step() }
    }

    // --- What happens to it ----------------------------------------------------------------------------------------

    /** The next change of the scene takes so long. */
    fun take(ms: Int, shape: (Float) -> Float = curve) { pace = Pace(ms, shape, Motion.now() + 200) }

    /** Pushes the newest candle so far up, or down below zero, and the others after it. */
    fun push(strong: Float) { if (!Motion.calm) { pushes = pushes + Push(Motion.now(), strong); Motion.flow() } }
    fun stir(x: Float, strong: Float) { swimmer = x to strong }

    /** Keeps the scale still while a level is dragged. */
    fun hold(on: Boolean) { held = if (on) geometry().let { it.lo to it.hi } else null }

    companion object {
        private val TIME_GRID = mapOf(1 to 1200.0, 5 to 7200.0, 15 to 14400.0) // seconds between time labels, per candle length
    }
}
