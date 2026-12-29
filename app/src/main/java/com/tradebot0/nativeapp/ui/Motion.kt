package com.tradebot0.nativeapp.ui

import android.animation.Animator
import android.animation.ObjectAnimator
import android.os.SystemClock
import android.view.Choreographer
import android.view.View
import android.view.ViewTreeObserver
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.setValue
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow

const val MOVE_MS = 420
const val LEAVE_MS = 200

/** How the time turns into the share of the way: curve starts fast and ends softly, swing also starts softly, for large things. */
val EASE = CubicBezierEasing(0.22f, 1f, 0.36f, 1f)
val curve: (Float) -> Float = { EASE.transform(it) }
val swing: (Float) -> Float = { x -> if (x < 0.5f) 4 * x * x * x else 1 - (2 - 2 * x).pow(3) / 2 }
val even: (Float) -> Float = { it }

/**
 * One clock for whatever moves on the picture because a number changed: the chart, the sun, trades on their way. Everything
 * on it moves in the same step, and what is drawn reads tick. It stands still when nothing moves. Main thread only.
 */
object Motion {
    /** Set when the user turned animations off in Android: then everything is at its goal at once. */
    var calm = false

    var tick by mutableLongStateOf(0L)
        private set

    private class Move(val start: Long, val ms: Int, val shape: (Float) -> Float, val paint: (Float) -> Unit)

    private val moves = ArrayList<Move>()
    private var running = false
    private var frame = 0.0 // when the picture of now began
    private var drawn = 0.0

    /** Set when the graphics chip cannot keep up. Water, which never rests, then gets by with 30 pictures a second. */
    var slow = false

    fun now(): Long = System.nanoTime() / 1_000_000

    /** The same for what is drawn: it passes in even steps, however late the work on a picture starts. */
    fun shown(): Double = now().let { if (it - frame < 50) frame else it.toDouble() }

    /** Something in the picture changed: it is drawn anew. */
    fun refresh() { tick++ }

    /** The picture moves by itself, like water: it is drawn again and again as long as whoever draws it asks for it. */
    fun flow() { if (!calm) wake() }

    /** Forgets everything that moves, when the app goes to the background. */
    fun rest() { moves.toList().forEach { it.paint(1f) }; moves.clear() }

    /** Runs paint(share) while share goes from 0 to 1. Returns what stops it. */
    fun tween(ms: Int = MOVE_MS, wait: Int = 0, shape: (Float) -> Float = curve, paint: (Float) -> Unit): () -> Unit {
        if (calm) { paint(1f); refresh(); return {} }
        val move = Move(now() + wait, ms, shape, paint)
        moves += move
        wake()
        return { moves -= move }
    }

    private fun wake() {
        if (running) return
        running = true
        Choreographer.getInstance().postFrameCallback(::beat)
    }

    /** nanos: when the display begins this picture. Steps measured from it are even, however late the work on it starts. */
    private fun beat(nanos: Long) {
        running = false
        frame = nanos / 1e6
        if (slow && moves.isEmpty() && frame - drawn < 30) return wake()
        drawn = frame
        for (move in moves.toList()) {
            val part = min(1f, max(0f, ((frame - move.start) / move.ms).toFloat()))
            if (part == 1f) moves -= move
            move.paint(move.shape(part))
        }
        tick++ // who draws moving water asks for the next picture, see flow
        if (moves.isNotEmpty()) wake()
    }
}

/**
 * Tells the phone that something moves in this window. While one picture follows another, an animation of Android's own runs
 * on it, which paints nothing: some phones (vivo) go by those. They show whatever moves without one and without a finger on
 * it at 60 pictures a second, on any display and whatever the app asks for. They forget it after three seconds, and miss the
 * start of one that has just ended, so every two seconds a new one takes over while the last one still runs.
 */
class Lively(private val window: View) : ViewTreeObserver.OnPreDrawListener {
    private var sign: Animator? = null
    private val still = Runnable { sign?.cancel(); sign = null }
    private var began = 0L
    private var last = 0L

    init { window.viewTreeObserver.addOnPreDrawListener(this) }

    override fun onPreDraw(): Boolean {
        val now = SystemClock.uptimeMillis()
        if (now - last < 60) {
            if (sign == null || now - began > 2000) {
                sign = ObjectAnimator.ofFloat(window, View.ALPHA, 1f, 1f).setDuration(2600).apply { start() }
                began = now
            }
            window.removeCallbacks(still)
            window.postDelayed(still, 1300) // prices come about once a second
        }
        last = now
        return true
    }
}
