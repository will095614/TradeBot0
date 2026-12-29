package com.tradebot0.nativeapp.ui

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.data.FillView
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin

/** The same numbers every time, from 0 to 1, that look like chance. */
private fun chance(i: Int, k: Int = 1): Float = (abs(sin((i + 1) * 12.9898 * k) * 43758.5453) % 1).toFloat()

private fun spark(pen: Pen, x: Float, y: Float, r: Float, color: Ink, alpha: Float) {
    pen.box(x - r, y - r, r * 2, r * 2, color, alpha, r)
    if (r > 1.4f) pen.light(x, y, r * 7, r * 7, color, alpha * 0.5f)
}

/**
 * The way of a trade into the market. A bead leaves from where the trade was made, and the money goes with it as a crowd of
 * drops, one for each $1,000. They swim along the last candles to the newest one, below them when it is a buy and above them
 * when it is a sale, and every candle they pass gives way. Where they arrive the newest candle is pushed up or down, and the
 * push runs back through the whole chart. When a position is closed, the drops come back to the card.
 */
class Flights(private val stage: Stage) {
    private class Flight(val out: Boolean, val from: Offset, val to: () -> Offset, val side: Int, val value: Double, val waits: Boolean = false) {
        var part = 0f
        var after = 0f
        val drops = List(max(10, min(60, (value / 1000).toInt()))) { floatArrayOf(chance(it), chance(it, 2), chance(it, 3)) }
    }

    private val flying = LinkedHashMap<String, Flight>()

    /** Where the cards of the seats and the result of the order are on the screen, in dp. */
    val spots = HashMap<String, Offset>()

    /** The cards themselves. */
    val boxes = HashMap<String, Rect>()

    /** Nobody is on the way any more. */
    fun land() { flying.clear(); stage.chart.stir(0f, 0f) }

    fun arriving(id: String) = flying[id].let { it != null && !it.out && it.part < 1 }

    private fun pair(p: Pair<Float, Float>) = Offset(p.first, p.second)

    private fun launch(id: String, f: Flight, done: () -> Unit = {}) {
        val chart = stage.chart
        if (Motion.calm || !chart.ready || stage.news) return done()
        flying[id] = f
        Motion.tween(FLY_MS, 0, even) { part ->
            if (flying[id] !== f) return@tween
            f.part = part
            if (!f.out) chart.stir(along(f, f.to(), part, 0.05f, 1f).x, if (part < 1 && !f.waits) f.side * 40 * max(0f, part * 2 - 1) else 0f)
            if (part < 1) return@tween
            if (!f.out) chart.push(f.side * (if (f.waits) 10f else 36 + min(32f, (f.value / 1800).toFloat())))
            Motion.tween(1100, 0, even) { after -> f.after = after; if (after == 1f && flying[id] === f) flying.remove(id) }
            done()
        }
    }

    /** The order of the user leaves from its button. limit: where it waits, null when it is filled at once. */
    fun send(side: Int, value: Double, from: Pair<Float, Float>, limit: Double?, done: () -> Unit) {
        val chart = stage.chart
        launch(YOU, Flight(false, pair(from), { if (limit != null) Offset(chart.price.first + 10, chart.level(limit)) else pair(chart.price) }, side, value, limit != null), done)
    }

    /** Every trade is seen, whoever made it: the bead comes from the card of its seat. */
    fun follow(f: FillView) {
        val chart = stage.chart
        val you = f.seat == YOU
        if (stage.news || !chart.ready || (if (you && f.isEntry) stage.scene != Scene.NONE else stage.scene != Scene.NONE && stage.scene != Scene.ORDER)) return
        val value = f.qty * f.price
        val card = spots[f.seat] ?: return
        if (f.isEntry) return launch(f.seat, Flight(false, card, { chart.place(Mark(f.seat, f.ts, f.price)).let(::pair) }, f.side, value))
        launch(f.seat, Flight(true, pair(chart.price), { spots[if (you && stage.scene == Scene.ORDER) "result" else f.seat] ?: card }, if (f.pnl < 0) -1 else 1, value))
        chart.push(-f.side * 14f)
    }

    /** Where something that left at share a and arrives at share b is when this much of the flight has passed. bow: how far aside it swings. */
    private fun along(f: Flight, goal: Offset, part: Float, a: Float, b: Float, bow: Float = 0.5f): Offset {
        val u = max(0f, min(1f, (part - a) / (b - a))).pow(1.35f)
        val v = 1 - u
        val off = bow - 0.5f
        val (x0, y0) = f.from
        val (x3, y3) = goal
        val x1: Float; val y1: Float; val x2: Float; val y2: Float
        if (f.out) { x1 = x0 + off * 110; y1 = y0 - 110 + off * 90; x2 = x3 + off * 90; y2 = y3 - 140 }
        else {
            x1 = (x0 + x3) / 2 - 90 + off * 120; y1 = if (f.side > 0) max(y0, y3) - 10 + off * 90 else min(y0, y3) - 150 + off * 120
            x2 = x3 * 0.1f + off * 120; y2 = y3 + f.side * (130 + off * 110)
        }
        return Offset(v.pow(3) * x0 + 3 * v * v * u * x1 + 3 * v * u * u * x2 + u.pow(3) * x3, v.pow(3) * y0 + 3 * v * v * u * y1 + 3 * v * u * u * y2 + u.pow(3) * y3)
    }

    /** The bead of a seat while it flies, and how large it is. */
    fun aloft(id: String): Pair<Offset, Float>? = flying[id]?.takeIf { !it.out && !it.waits && it.part < 1 }?.let { along(it, it.to(), it.part, 0.05f, 1f) to 1.7f - 0.7f * it.part }

    fun paint(pen: Pen) {
        if (flying.isNotEmpty() && stage.news) land()
        for (f in flying.values.toList()) {
            val goal = f.to()
            val color = rgba(if (f.side > 0) "#86E6C6" else "#FFB39A")
            pen.above()
            if (f.part < 1) {
                f.drops.forEachIndexed { i, (p, q, r) ->
                    val a = p * 0.24f
                    val b = 0.86f + q * 0.13f
                    if (f.part <= a || f.part >= b) return@forEachIndexed
                    val apart = 1 - (f.part - a) / (b - a)
                    val size = 1.5f + r * 2.2f
                    val at = along(f, goal, f.part, a, b, r)
                    val dx = (chance(i, 4) - 0.5f) * 90 * apart
                    val dy = (chance(i, 5) - 0.5f) * 50 * apart
                    val alpha = min(1f, (1 - apart) * 9)
                    for (k in 1..3) {
                        val was = along(f, goal, f.part - k * 0.009f, a, b, r)
                        val s = size * (1 - k * 0.22f)
                        pen.box(was.x + dx - s, was.y + dy - s, s * 2, s * 2, color, alpha * (0.5f - k * 0.13f), s)
                    }
                    spark(pen, at.x + dx, at.y + dy, size, color, alpha)
                }
                if (!f.out && !f.waits) for (k in 14 downTo 1) {
                    val at = along(f, goal, f.part - k * 0.008f, 0.05f, 1f)
                    val s = (15 - k) * 0.9f
                    pen.box(at.x - s, at.y - s, s * 2, s * 2, color, 0.3f * (1 - k / 14f), s)
                }
            } else if (!f.out) {
                // It has arrived: light, a splash, and a wave through the picture.
                val t = f.after * 1.1f
                val left = (1 - f.after).pow(2)
                val (x, y) = goal
                if (!f.waits) pen.wave(x, y, 900 * (1 - exp(-t * 2.4f)), 13 * exp(-t * 2.8f))
                pen.light(x, y, 54 + 180 * f.after, 54 + 150 * f.after, color, left)
                pen.light(x, y, 20 + 32 * f.after, 20 + 32 * f.after, WHITE, left)
                pen.light(x, y, 11 + 24 * f.after, 170f, color, left)
                for (i in 0 until 26) spark(pen, x + (chance(i) - 0.5f) * 340 * t, y - (90 + chance(i, 2) * 250) * t + 330 * t * t, 1 + chance(i, 3) * 1.8f, color, left)
            }
        }
    }

    /** What the clash does to the picture: a flash, a wave, and sparks that fall into the water. */
    fun clash(pen: Pen) {
        val age = if (stage.clashed > 0) (Motion.now() - stage.clashed) / 1000f * SLOW else 9f
        if (age > 1.7f) return
        val x = pen.w / 2
        val y = pen.h * CLASH_AT
        val fade = exp(-age * 2.6f)
        val jolt = 6 * exp(-age * 9)
        val light = blend("#FFE2B4", "#DCE8FF", stage.night)
        pen.wave(x, y, 1100 * (1 - exp(-age * 1.9f)), 26 * fade, sin(age * 90) * jolt * 0.6f, cos(age * 74) * jolt)
        pen.above()
        val flash = exp(-age * 5.5f)
        val reach = pen.h * 0.42f * (1 - exp(-age * 2.6f))
        if (flash > 0.01f) {
            pen.light(x, y, pen.w * 0.8f, pen.h * 0.42f, light, flash * 0.9f)
            pen.light(x, y, pen.w * 0.9f, 26 + 90 * age, WHITE, flash)
            pen.light(x, y, 14f, pen.h * 0.3f, WHITE, flash * 0.8f)
        }
        for ((vx, vy, r, life) in SPARKS) if (age < life) spark(pen, x + vx * reach, y + vy * reach + 260 * age * age, r, light, 1 - age / life)
        Motion.flow()
    }

    companion object {
        const val CLASH_AT = 0.5f
        private const val FLY_MS = 1350
        private const val SLOW = 0.5f
        private val WHITE = rgba("#FFFFFF")
        private val SPARKS = List(80) { i ->
            val turn = chance(i) * 6.283f
            val fast = 0.12f + chance(i, 6).pow(1.6f) * 1.1f
            floatArrayOf(cos(turn) * fast, sin(turn) * fast - 0.35f * chance(i, 2), 0.8f + chance(i, 3).pow(3) * 2.6f, 0.7f + chance(i, 5) * 0.9f)
        }
    }
}
